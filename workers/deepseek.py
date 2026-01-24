#!/usr/bin/env python3
"""
DeepSeek OCR Worker - Chạy trong conda env: vllm
Xử lý OCR bằng DeepSeek + vLLM
"""

import sys
import json
import os
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
#

def main(config_path: str):
    """
    Main worker function cho DeepSeek engine
    
    Args:
        config_path: Đường dẫn tới file config JSON
    """
    # Load config
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    input_path = config['input_path']
    output_dir = config['output_dir']
    job_id = config['job_id']
    
    print(f"🚀 [DeepSeek Worker] Starting...")
    print(f"   Input: {input_path}")
    print(f"   Output: {output_dir}")
    print(f"   Job ID: {job_id}")
    
    try:
        # Import từ đúng modules
        from app.utils.utils import pdf_to_images_high_quality
        from app.services.processor import preprocess_batch, generate_ocr
        from app.utils.postprocess_md import process_ocr_output, extract_content, clean_markdown_universal
        from app.utils.postprocess_json import process_ocr_to_blocks
        from app.core.model_init import llm, sampling_params
        from app.config import PROMPT, CHUNK_SIZE
        import torch
        
        # Check GPU
        if torch.cuda.is_available():
            print(f"✅ GPU: {torch.cuda.get_device_name(0)}")
        else:
            print("⚠️  GPU not available")
        
        # Get PDF info
        import fitz
        doc = fitz.open(input_path)
        total_pages = len(doc)
        doc.close()
        
        print(f"📄 Total pages: {total_pages}")
        
        # Process in batches with progress logging
        all_blocks = []
        full_clean_md = ""
        full_raw_md = ""
        
        for i in range(0, total_pages, CHUNK_SIZE):
            start = i
            end = min(i + CHUNK_SIZE, total_pages)
            progress = (end / total_pages) * 100
            print(f"📦 Processing pages {start+1}-{end}/{total_pages} ({progress:.1f}%)")
            
            # PDF to images
            print(f"   🖼️  Converting PDF pages to images...")
            images = pdf_to_images_high_quality(input_path, start_page=start, end_page=end)
            print(f"   ✅ Got {len(images)} images")
            
            # Preprocess
            print(f"   🔧 Preprocessing batch...")
            batch_inputs, processed_images = preprocess_batch(images, PROMPT)
            
            # Inference
            print(f"   🤖 Running DeepSeek OCR inference...")
            outputs = generate_ocr(llm, batch_inputs, sampling_params)
            print(f"   ✅ Got {len(outputs)} outputs")
            
            # Post-process - save images to output_dir/images/
            print(f"   📝 Post-processing outputs...")
            clean_md, raw_md, _ = process_ocr_output(outputs, processed_images, out_path=output_dir)
            full_clean_md += clean_md
            full_raw_md += raw_md if raw_md else ""
            
            # Extract blocks
            for page_offset, output in enumerate(outputs):
                raw_text = output.outputs[0].text if hasattr(output, 'outputs') else str(output)
                cleaned = extract_content(raw_text, job_id)
                page_idx = start + page_offset
                
                blocks = process_ocr_to_blocks(cleaned, page_idx=page_idx)
                all_blocks.extend(blocks)
            
            print(f"   ✅ Batch complete: {len(blocks)} blocks extracted")
            
            # Clear GPU cache
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        
        # ========== SAVE OUTPUT FILES ==========
        import os
        from datetime import datetime, timezone
        
        # Get original filename
        original_filename = Path(input_path).name
        
        # Apply markdown cleaning
        print(f"🧹 Cleaning markdown output...")
        full_clean_md = clean_markdown_universal(full_clean_md)
        print(f"   ✅ Cleaned: {len(full_clean_md)} chars")
        
        # Build document structure theo schema mới
        print("📦 Building document structure...")
        
        # Group blocks by page
        pages_content = {}
        for block in all_blocks:
            # Use first page if page_idx not present 
            page_num = 1  # DeepSeek doesn't track page info in blocks
            if page_num not in pages_content:
                pages_content[page_num] = []
            pages_content[page_num].append(block)
        
        # Build content array
        content = []
        for page_num in sorted(pages_content.keys()):
            content.append({
                "page_number": page_num,
                "blocks": pages_content[page_num]
            })
        
        document = {
            "document": {
                "metadata": {
                    "engine": "DeepSeek",
                    "job_id": job_id,
                    "total_pages": total_pages,
                    "processed_at": datetime.now(timezone.utc).isoformat()
                },
                "content": content
            }
        }
        
        # 1. Save Raw Markdown
        raw_md_path = os.path.join(output_dir, f"{job_id}_raw.md")
        with open(raw_md_path, "w", encoding="utf-8") as f:
            f.write(full_raw_md)
        print(f"💾 Saved raw markdown: {raw_md_path}")
        
        # 2. Save Clean Markdown
        clean_md_path = os.path.join(output_dir, f"{job_id}.md")
        with open(clean_md_path, "w", encoding="utf-8") as f:
            f.write(full_clean_md)
        print(f"💾 Saved clean markdown: {clean_md_path}")
        
        # 3. Save Document JSON (schema mới)
        doc_path = os.path.join(output_dir, f"{job_id}.json")
        with open(doc_path, "w", encoding="utf-8") as f:
            json.dump(document, f, ensure_ascii=False, indent=2)
        print(f"💾 Saved document: {doc_path}")
        
        # 4. Save result summary
        output_json = Path(output_dir) / f"{job_id}_result.json"
        result = {
            "status": "success",
            "engine": "deepseek",
            "job_id": job_id,
            "total_pages": total_pages,
            "total_blocks": len(all_blocks),
            "output_files": {
                "raw_markdown": f"{job_id}_raw.md",
                "clean_markdown": f"{job_id}.md",
                "document": f"{job_id}.json",
                "images_dir": "images/"
            },
            "processed_at": datetime.now(timezone.utc).isoformat()
        }
        
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        print(f"✅ [DeepSeek Worker] Completed! Blocks: {len(all_blocks)}")
        print(f"   Output files:")
        print(f"   - {raw_md_path}")
        print(f"   - {clean_md_path}")
        print(f"   - {doc_path}")
        print(f"   - {output_dir}/images/")
        
        return 0
        
    except Exception as e:
        print(f"❌ [DeepSeek Worker] Error: {e}")
        import traceback
        traceback.print_exc()
        
        # Save error result
        output_json = Path(output_dir) / f"{job_id}_result.json"
        result = {
            "status": "failed",
            "engine": "deepseek",
            "error": str(e)
        }
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        return 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python worker_deepseek.py <config_json_path>")
        sys.exit(1)
    
    config_path = sys.argv[1]
    exit_code = main(config_path)
    sys.exit(exit_code)
