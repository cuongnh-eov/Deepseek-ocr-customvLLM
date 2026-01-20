#!/usr/bin/env python3
"""
MinerU OCR Worker - Chạy trong conda env: mineru
Xử lý OCR bằng MinerU Python API (không dùng CLI)
Output format giống hệt DeepSeek
"""

import sys
import json
import os
import shutil
from pathlib import Path
from datetime import datetime, timezone

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


def main(config_path: str):
    """
    Main worker function cho MinerU engine
    
    Args:
        config_path: Đường dẫn tới file config JSON
    """
    # Load config
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    input_path = config['input_path']
    output_dir = config['output_dir']
    job_id = config['job_id']
    
    print(f"🚀 [MinerU Worker] Starting...")
    print(f"   Input: {input_path}")
    print(f"   Output: {output_dir}")
    print(f"   Job ID: {job_id}")
    
    try:
        # Download models if missing
        models_dir = Path.home() / ".cache" / "mineru" / "models"
        mfd_model = models_dir / "MFD" / "YOLO" / "yolo_v8_ft.pt"
        
        if not mfd_model.exists():
            print("⚠️  Models not found, downloading...")
            import urllib.request
            
            mfd_model.parent.mkdir(parents=True, exist_ok=True)
            try:
                print("🔄 Downloading MFD model...")
                url = "https://huggingface.co/wanderingmist/mineru-models/resolve/main/MFD/YOLO/yolo_v8_ft.pt"
                urllib.request.urlretrieve(url, str(mfd_model))
                print("✅ MFD model downloaded")
            except Exception as e:
                print(f"⚠️  Could not download MFD model: {e}")
                print("📝 Continuing with hope PaddleOCR is available...")
        
        # Import MinerU modules
        import torch
        from magic_pdf.data.data_reader_writer import FileBasedDataWriter, FileBasedDataReader
        from magic_pdf.data.dataset import PymuDocDataset
        from magic_pdf.model.doc_analyze_by_custom_model import doc_analyze
        from magic_pdf.config.enums import SupportedPdfParseMethod
        
        # Check GPU
        if torch.cuda.is_available():
            print(f"✅ GPU: {torch.cuda.get_device_name(0)}")
            device = "cuda"
        else:
            print("⚠️  GPU not available, using CPU")
            device = "cpu"
        
        # Prepare paths
        input_path = Path(input_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Create images folder
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        
        original_filename = input_path.name
        file_stem = input_path.stem
        
        print(f"📄 Processing: {original_filename}")
        
        # Read PDF bytes
        with open(input_path, "rb") as f:
            pdf_bytes = f.read()
        
        # Create dataset
        dataset = PymuDocDataset(pdf_bytes)
        
        # Analyze document with model
        print("🔍 Analyzing document structure...")
        
        # Use auto method - will detect if text-based or scanned PDF
        if dataset.classify() == SupportedPdfParseMethod.OCR:
            print("📷 Detected: Scanned PDF → Using OCR mode")
            parse_method = "ocr"
        else:
            print("📝 Detected: Text-based PDF → Using TXT mode")
            parse_method = "txt"
        
        # Setup writers
        image_writer = FileBasedDataWriter(str(images_dir))
        
        # Create temp directory for MinerU internal output
        temp_dir = output_dir / "_temp_mineru"
        temp_dir.mkdir(parents=True, exist_ok=True)
        
        # Parse with MinerU
        print(f"📦 Parsing with method: {parse_method}...")
        
        # Run document analysis
        infer_result = dataset.apply(
            doc_analyze,
            ocr=True if parse_method == "ocr" else False
        )
        
        # Apply pipe result
        from magic_pdf.pipe.UNIPipe import UNIPipe
        from magic_pdf.pipe.OCRPipe import OCRPipe
        from magic_pdf.pipe.TXTPipe import TXTPipe
        
        model_json = []  # Model output placeholder
        
        if parse_method == "ocr":
            pipe = OCRPipe(pdf_bytes, model_json, image_writer)
        else:
            pipe = TXTPipe(pdf_bytes, model_json, image_writer)
        
        # Execute pipe
        pipe.pipe_classify()
        pipe.pipe_analyze()
        pipe.pipe_parse()
        
        # Get markdown content
        md_content = pipe.pipe_mk_markdown(
            str(images_dir),
            drop_mode="none",
            md_make_mode="mm_markdown"
        )
        
        # Get content list (blocks)
        content_list = pipe.pipe_mk_uni_format(str(images_dir), drop_mode="none")
        
        print(f"✅ Extracted {len(content_list)} pages")
        
        # Convert MinerU content_list to DeepSeek format blocks
        blocks = []
        total_pages = len(content_list) if content_list else 1
        
        for page_idx, page_content in enumerate(content_list):
            if not isinstance(page_content, list):
                page_content = [page_content]
            
            for item in page_content:
                if not isinstance(item, dict):
                    continue
                
                item_type = item.get("type", "").lower()
                
                if item_type in ["text", "paragraph"]:
                    text = item.get("text", "") or item.get("content", "")
                    if text and text.strip():
                        blocks.append({
                            "type": "text",
                            "text": text.strip(),
                            "page_idx": page_idx
                        })
                
                elif item_type in ["title", "heading"]:
                    text = item.get("text", "") or item.get("content", "")
                    if text and text.strip():
                        blocks.append({
                            "type": "text",
                            "text": text.strip(),
                            "page_idx": page_idx
                        })
                
                elif item_type == "image":
                    img_path = item.get("img_path", "")
                    if img_path:
                        # Normalize path
                        if not img_path.startswith("images/"):
                            img_path = f"images/{Path(img_path).name}"
                        blocks.append({
                            "type": "image",
                            "img_path": img_path,
                            "image_caption": item.get("caption", []),
                            "page_idx": page_idx
                        })
                
                elif item_type == "table":
                    table_body = item.get("table_body", "") or item.get("content", "")
                    if table_body:
                        blocks.append({
                            "type": "table",
                            "table_body": table_body,
                            "table_caption": item.get("caption", []),
                            "validation": {},
                            "page_idx": page_idx
                        })
        
        print(f"✅ Converted to {len(blocks)} blocks")
        
        # ========== SAVE OUTPUT FILES ==========
        
        # 1. Save Raw Markdown
        raw_md_path = output_dir / f"{job_id}_raw.md"
        with open(raw_md_path, "w", encoding="utf-8") as f:
            f.write(md_content)
        print(f"💾 Saved raw markdown: {raw_md_path}")
        
        # 2. Save Clean Markdown (same as raw for MinerU)
        clean_md_path = output_dir / f"{job_id}.md"
        with open(clean_md_path, "w", encoding="utf-8") as f:
            f.write(md_content)
        print(f"💾 Saved clean markdown: {clean_md_path}")
        
        # 3. Save Blocks JSON with metadata
        blocks_data = {
            "metadata": {
                "source_filename": original_filename,
                "total_pages": total_pages,
                "processed_at": datetime.now(timezone.utc).isoformat(),
                "engine": "mineru"
            },
            "content": blocks
        }
        blocks_path = output_dir / "blocks.json"
        with open(blocks_path, "w", encoding="utf-8") as f:
            json.dump(blocks_data, f, ensure_ascii=False, indent=2)
        print(f"💾 Saved blocks: {blocks_path}")
        
        # 4. Save result summary
        output_json = output_dir / f"{job_id}_result.json"
        result = {
            "status": "success",
            "engine": "mineru",
            "total_pages": total_pages,
            "blocks_count": len(blocks),
            "files": {
                "raw_md": f"{job_id}_raw.md",
                "clean_md": f"{job_id}.md",
                "blocks": "blocks.json",
                "images": "images/"
            }
        }
        
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        # Cleanup temp dir
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)
        
        print(f"✅ [MinerU Worker] Completed! Blocks: {len(blocks)}")
        print(f"   Output files:")
        print(f"   - {raw_md_path}")
        print(f"   - {clean_md_path}")
        print(f"   - {blocks_path}")
        print(f"   - {images_dir}/")
        
        # Clear GPU cache
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        
        return 0
        
    except ImportError as e:
        print(f"❌ [MinerU Worker] Import Error: {e}")
        print("   Please install: pip install magic-pdf[full]")
        
        # Fallback: try CLI method
        return fallback_cli_method(input_path, output_dir, job_id)
        
    except Exception as e:
        print(f"❌ [MinerU Worker] Error: {e}")
        import traceback
        traceback.print_exc()
        
        # Save error result
        output_json = Path(output_dir) / f"{job_id}_result.json"
        result = {
            "status": "failed",
            "engine": "mineru",
            "error": str(e)
        }
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        return 1


def fallback_cli_method(input_path, output_dir, job_id):
    """Fallback: Use CLI if Python API fails"""
    import subprocess
    from datetime import datetime, timezone
    
    print("🔄 Trying CLI fallback method...")
    
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    
    # Create images folder
    images_dir = output_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    
    # Run magic-pdf CLI
    cmd = [
        "magic-pdf",
        "-p", str(input_path),
        "-o", str(output_dir),
        "-m", "auto"
    ]
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600
        )
        
        if result.returncode != 0:
            raise RuntimeError(f"CLI failed: {result.stderr}")
        
        # Find and read output files
        file_stem = input_path.stem
        
        # Search for content_list.json
        json_files = list(output_dir.rglob(f"*content_list*.json"))
        md_files = list(output_dir.rglob(f"*.md"))
        
        blocks = []
        md_content = ""
        
        if json_files:
            with open(json_files[0], "r", encoding="utf-8") as f:
                content_list = json.load(f)
            
            # Convert to blocks
            for page_idx, page in enumerate(content_list if isinstance(content_list, list) else [content_list]):
                if isinstance(page, list):
                    for item in page:
                        if item.get("type") == "text":
                            blocks.append({
                                "type": "text",
                                "text": item.get("text", ""),
                                "page_idx": page_idx
                            })
                        elif item.get("type") == "image":
                            blocks.append({
                                "type": "image",
                                "img_path": item.get("img_path", ""),
                                "image_caption": [],
                                "page_idx": page_idx
                            })
                        elif item.get("type") == "table":
                            blocks.append({
                                "type": "table",
                                "table_body": item.get("text", ""),
                                "table_caption": [],
                                "validation": {},
                                "page_idx": page_idx
                            })
        
        if md_files:
            with open(md_files[0], "r", encoding="utf-8") as f:
                md_content = f.read()
        
        # Save output files
        original_filename = input_path.name
        total_pages = len(set(b.get("page_idx", 0) for b in blocks)) if blocks else 1
        
        # Save markdown files
        raw_md_path = output_dir / f"{job_id}_raw.md"
        clean_md_path = output_dir / f"{job_id}.md"
        with open(raw_md_path, "w", encoding="utf-8") as f:
            f.write(md_content)
        with open(clean_md_path, "w", encoding="utf-8") as f:
            f.write(md_content)
        
        # Save blocks
        blocks_data = {
            "metadata": {
                "source_filename": original_filename,
                "total_pages": total_pages,
                "processed_at": datetime.now(timezone.utc).isoformat(),
                "engine": "mineru"
            },
            "content": blocks
        }
        blocks_path = output_dir / "blocks.json"
        with open(blocks_path, "w", encoding="utf-8") as f:
            json.dump(blocks_data, f, ensure_ascii=False, indent=2)
        
        # Save result
        output_json = output_dir / f"{job_id}_result.json"
        result = {
            "status": "success",
            "engine": "mineru",
            "total_pages": total_pages,
            "blocks_count": len(blocks),
            "files": {
                "raw_md": f"{job_id}_raw.md",
                "clean_md": f"{job_id}.md",
                "blocks": "blocks.json",
                "images": "images/"
            }
        }
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        print(f"✅ [MinerU Worker] CLI fallback completed! Blocks: {len(blocks)}")
        return 0
        
    except Exception as e:
        print(f"❌ [MinerU Worker] CLI fallback failed: {e}")
        
        output_json = output_dir / f"{job_id}_result.json"
        result = {
            "status": "failed",
            "engine": "mineru",
            "error": str(e)
        }
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        return 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python worker_mineru.py <config_json_path>")
        sys.exit(1)
    
    config_path = sys.argv[1]
    exit_code = main(config_path)
    sys.exit(exit_code)
