#!/usr/bin/env python3
"""
MinerU OCR Worker - Sử dụng mineru CLI thực sự (v2.7+)
Chạy trong conda env: mineru
"""

import sys
import json
import os
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timezone
import re
#
# Import common utilities
from workers.common import (
    clean_markdown,
    rename_images_to_standard_format,
    update_markdown_image_paths,
    process_ocr_to_blocks,
    process_single_markdown_to_document,
    parse_html_table,
    validate_financial_rows,
    save_outputs
)


def process_content_list_to_blocks(content_list, images_dir, rename_map=None):
    """
    Convert MinerU content_list to blocks format theo schema mới
    
    Block types:
    - {"type": "paragraph", "text": "..."}
    - {"type": "heading", "level": N, "text": "..."}
    - {"type": "image", "source": "..."}
    - {"type": "table", "table_id": "tbl_XX", "rows": [[...]], "validation": "..."}
    """
    blocks = []
    table_counter = 1
    
    for item in content_list:
        item_type = item.get("type", "")
        
        if item_type == "text":
            text = item.get("text", "")
            if text.strip():
                # Check if it's a heading (starts with #)
                heading_match = re.match(r'^(#+)\s*(.*)', text.strip())
                if heading_match:
                    blocks.append({
                        "type": "heading",
                        "level": len(heading_match.group(1)),
                        "text": heading_match.group(2).strip()
                    })
                else:
                    blocks.append({
                        "type": "paragraph",
                        "text": text.strip()
                    })
        
        elif item_type == "image":
            img_path = item.get("img_path", "")
            if img_path:
                img_filename = Path(img_path).name
                # Apply rename map if available
                if rename_map and img_filename in rename_map:
                    img_filename = rename_map[img_filename]
                blocks.append({
                    "type": "image",
                    "source": f"images/{img_filename}"
                })
        
        elif item_type == "table":
            raw_table = item.get("table_body", "") or item.get("text", "")
            
            # Parse HTML table to rows
            if '<table' in raw_table.lower():
                table_rows = parse_html_table(raw_table)
            else:
                # Markdown table - parse it
                lines = raw_table.strip().split('\n')
                table_rows = []
                for line in lines:
                    if line.strip().startswith('|') and not re.match(r'^\|[-:| ]+\|$', line.strip()):
                        cells = [c.strip() for c in line.strip('|').split('|')]
                        if cells:
                            table_rows.append(cells)
            
            if table_rows:
                val_result = validate_financial_rows(table_rows)
                blocks.append({
                    "type": "table",
                    "table_id": f"tbl_{table_counter:02d}",
                    "rows": table_rows,
                    "validation": val_result
                })
                table_counter += 1
    
    return blocks


def main(config_path: str):
    """
    Main worker function cho MinerU engine
    Sử dụng mineru CLI v2.7+ với backend pipeline
    """
    # Load config
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    input_path = config['input_path']
    output_dir = config['output_dir']
    job_id = config['job_id']
    
    print(f"🚀 [MinerU Worker] Starting with mineru CLI v2.7+...")
    print(f"   Input: {input_path}")
    print(f"   Output: {output_dir}")
    print(f"   Job ID: {job_id}")
    
    try:
        import torch
        
        # Check GPU
        if torch.cuda.is_available():
            print(f"✅ GPU: {torch.cuda.get_device_name(0)}")
        else:
            print("⚠️  GPU not available, using CPU")
        
        # Prepare paths
        input_path = Path(input_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Tạo thư mục tạm cho MinerU output
        temp_output = output_dir / "_mineru_temp"
        temp_output.mkdir(parents=True, exist_ok=True)
        
        original_filename = input_path.name
        file_stem = input_path.stem
        
        print(f"📄 Processing: {original_filename}")
        
        # Chạy mineru CLI với backend pipeline
        print(f"🔍 Running mineru CLI...")
        print(f"   📊 Progress: Initializing MinerU pipeline...")
        
        # Determine device
        device = "cuda" if torch.cuda.is_available() else "cpu"
        
        cmd = [
            "mineru",
            "-p", str(input_path),
            "-o", str(temp_output),
            "-b", "pipeline",  # Use pipeline backend - more general, no VLM needed
            "-m", "auto",      # auto detect OCR or TXT mode
            "-d", device,      # device: cuda or cpu
        ]
        
        print(f"   Command: {' '.join(cmd)}")
        print(f"   📊 Progress: Running document conversion...")
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,  # 10 minutes timeout
            env={**os.environ, 'DISABLE_MODEL_SOURCE_CHECK': 'True'}
        )
        
        print(f"   📊 Progress: Conversion completed")
        if result.stdout:
            # Print last few lines of stdout for progress
            lines = result.stdout.strip().split('\n')
            for line in lines[-5:]:
                if line.strip():
                    print(f"   {line}")
        if result.stderr:
            print(f"   ⚠️  stderr: {result.stderr[:200]}")
        
        if result.returncode != 0:
            print(f"⚠️  mineru exit code: {result.returncode}")
        
        print(f"✅ mineru CLI completed")
        
        # Tìm thư mục output của MinerU
        # MinerU 2.7+ tạo: temp_output/filename/auto/
        # Ví dụ: temp_output/ae4fc40c35e64cc29ebb036b0330b69b_Bảo trì dự trên rủi ro/auto/
        mineru_output = None
        
        # Tìm thư mục auto trong temp_output
        # MinerU tạo thư mục với tên file (không có extension) / auto /
        auto_dirs = list(temp_output.glob("*/auto"))
        if auto_dirs:
            mineru_output = auto_dirs[0]
        else:
            # Fallback: tìm đệ quy file .md
            md_files = list(temp_output.glob("**/*.md"))
            if md_files:
                mineru_output = md_files[0].parent
        
        print(f"📁 MinerU output: {mineru_output}")
        
        # Đọc kết quả từ MinerU
        full_raw_md = ""
        all_blocks = []
        
        if mineru_output and mineru_output.exists():
            # Tìm file markdown
            md_files = list(mineru_output.glob("*.md"))
            if md_files:
                md_file = md_files[0]
                print(f"📄 Found markdown: {md_file.name}")
                with open(md_file, 'r', encoding='utf-8') as f:
                    full_raw_md = f.read()
                print(f"   Content length: {len(full_raw_md)} chars")
            
            # Tìm file content_list.json (tên file chứa _content_list.json)
            content_list_files = list(mineru_output.glob("*_content_list.json"))
            if not content_list_files:
                content_list_files = list(mineru_output.glob("*content_list*.json"))
            
            content_list = []
            if content_list_files:
                cl_file = content_list_files[0]
                print(f"📄 Found: {cl_file.name}")
                with open(cl_file, 'r', encoding='utf-8') as f:
                    content_list = json.load(f)
            
            # Rename và copy images với format chuẩn 0_0.jpg
            images_dir = output_dir / "images"
            images_dir.mkdir(parents=True, exist_ok=True)
            
            rename_map = {}
            mineru_images = mineru_output / "images"
            if mineru_images.exists():
                print(f"📷 Renaming images to standard format...")
                rename_map = rename_images_to_standard_format(mineru_images, images_dir)
                print(f"   ✅ Renamed {len(rename_map)} images")
                for old_name, new_name in list(rename_map.items())[:5]:
                    print(f"      {old_name} -> {new_name}")
                if len(rename_map) > 5:
                    print(f"      ... and {len(rename_map) - 5} more")
            
            # Update image paths trong markdown
            if rename_map and full_raw_md:
                full_raw_md = update_markdown_image_paths(full_raw_md, rename_map)
                print(f"   ✅ Updated image paths in markdown")
            
            print(f"   📁 Images saved to: {images_dir}")
            print(f"   📁 Total images: {len(list(images_dir.glob('*')))}")
        
        # Luôn parse blocks từ markdown để giữ heading structure
        if full_raw_md:
            print("📝 Parsing blocks from markdown (preserves headings)...")
            all_blocks = process_ocr_to_blocks(full_raw_md)
        
        # Clean markdown
        print("🧹 Cleaning markdown...")
        clean_md = clean_markdown(full_raw_md) if full_raw_md else ""
        print(f"   ✅ Cleaned: {len(clean_md)} chars")
        
        # Count pages - MinerU doesn't provide page info, use block count estimation
        page_count = max(1, len(all_blocks) // 20) if all_blocks else 1
        
        # Build document structure theo schema mới
        print("📦 Building document structure...")
        document = {
            "document": {
                "metadata": {
                    "engine": "MinerU",
                    "job_id": job_id,
                    "total_pages": page_count,
                    "processed_at": datetime.now(timezone.utc).isoformat()
                },
                "content": [
                    {
                        "page_number": 1,
                        "blocks": all_blocks
                    }
                ]
            }
        }
        
        # Lưu outputs theo format chuẩn
        print("💾 Saving outputs...")
        
        saved_files = save_outputs(
            output_dir=output_dir,
            job_id=job_id,
            engine="mineru",
            raw_md=full_raw_md,
            clean_md=clean_md,
            document=document,
            total_pages=page_count
        )
        
        print(f"✅ Raw markdown: {job_id}_raw.md ({len(full_raw_md)} chars)")
        print(f"✅ Clean markdown: {job_id}.md ({len(clean_md)} chars)")
        print(f"✅ Document JSON: {job_id}.json ({len(all_blocks)} blocks)")
        
        # Cleanup temp directory
        if temp_output.exists():
            shutil.rmtree(temp_output)
            print("🗑️  Cleaned up temp directory")
        
        print(f"✅ [SUCCESS] Processing complete!")
        print(f"   📝 {len(all_blocks)} blocks extracted")
        print(f"   📷 Images in: images/")
        
        # Return result JSON path
        result_json = {
            "job_id": job_id,
            "status": "completed",
            "model": "mineru",
            "total_pages": page_count,
            "total_blocks": len(all_blocks)
        }
        return json.dumps(result_json)
        
    except Exception as e:
        print(f"❌ [ERROR] {e}")
        import traceback
        traceback.print_exc()
        
        # Save error result
        error_result = {
            "job_id": job_id,
            "status": "failed",
            "model": "mineru",
            "error": str(e),
            "failed_at": datetime.now(timezone.utc).isoformat()
        }
        
        result_path = Path(output_dir) / f"{job_id}_result.json"
        result_path.parent.mkdir(parents=True, exist_ok=True)
        with open(result_path, 'w', encoding='utf-8') as f:
            json.dump(error_result, f, ensure_ascii=False, indent=2)
        
        raise


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python worker_mineru.py <config_path>")
        sys.exit(1)
    
    config_path = sys.argv[1]
    result = main(config_path)
    print(result)
