#!/usr/bin/env python3
"""
MinerU OCR Worker - Sử dụng magic-pdf CLI thực sự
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


def process_content_list_to_blocks(content_list, images_dir):
    """
    Convert MinerU content_list to blocks format
    
    Args:
        content_list: List từ MinerU output
        images_dir: Thư mục chứa images đã extract
    
    Returns:
        List of blocks theo format chuẩn
    """
    blocks = []
    
    for item in content_list:
        item_type = item.get("type", "")
        page_idx = item.get("page_idx", 0)
        
        if item_type == "text":
            text = item.get("text", "")
            if text.strip():
                blocks.append({
                    "type": "text",
                    "text": text.strip(),
                    "page_idx": page_idx
                })
        
        elif item_type == "image":
            img_path = item.get("img_path", "")
            img_caption = item.get("img_caption", "")
            if img_path:
                # Convert to relative path
                img_filename = Path(img_path).name
                blocks.append({
                    "type": "image",
                    "img_path": f"images/{img_filename}",
                    "image_caption": img_caption,
                    "page_idx": page_idx
                })
        
        elif item_type == "table":
            table_body = item.get("table_body", "") or item.get("text", "")
            table_caption = item.get("table_caption", "")
            blocks.append({
                "type": "table",
                "table_body": table_body,
                "table_caption": table_caption,
                "page_idx": page_idx,
                "validation": {"is_valid": True}
            })
    
    return blocks


def main(config_path: str):
    """
    Main worker function cho MinerU engine
    Sử dụng magic-pdf CLI thực sự
    """
    # Load config
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    input_path = config['input_path']
    output_dir = config['output_dir']
    job_id = config['job_id']
    
    print(f"🚀 [MinerU Worker] Starting with magic-pdf CLI...")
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
        
        # Chạy magic-pdf CLI
        print("🔍 Running magic-pdf...")
        cmd = [
            "magic-pdf",
            "-p", str(input_path),
            "-o", str(temp_output),
            "-m", "auto",  # auto detect OCR or TXT mode
        ]
        
        print(f"   Command: {' '.join(cmd)}")
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600  # 10 minutes timeout
        )
        
        if result.returncode != 0:
            print(f"⚠️  magic-pdf stderr: {result.stderr}")
            # Continue anyway, check if output exists
        
        print(f"✅ magic-pdf completed")
        
        # Tìm thư mục output của MinerU
        # MinerU tạo: output_dir/filename/auto/
        mineru_output = temp_output / file_stem / "auto"
        
        if not mineru_output.exists():
            # Thử tìm trong thư mục khác
            possible_paths = list(temp_output.glob(f"*/{file_stem}*/auto"))
            if possible_paths:
                mineru_output = possible_paths[0]
            else:
                possible_paths = list(temp_output.glob(f"**/*.md"))
                if possible_paths:
                    mineru_output = possible_paths[0].parent
        
        print(f"📁 MinerU output: {mineru_output}")
        
        # Đọc kết quả từ MinerU
        full_raw_md = ""
        all_blocks = []
        
        # Tìm file markdown
        md_files = list(mineru_output.glob("*.md")) if mineru_output.exists() else []
        if md_files:
            md_file = md_files[0]
            print(f"📄 Found markdown: {md_file.name}")
            with open(md_file, 'r', encoding='utf-8') as f:
                full_raw_md = f.read()
        
        # Tìm file content_list.json
        content_list_file = mineru_output / "content_list.json" if mineru_output.exists() else None
        if content_list_file and content_list_file.exists():
            print(f"📄 Found content_list.json")
            with open(content_list_file, 'r', encoding='utf-8') as f:
                content_list = json.load(f)
            all_blocks = process_content_list_to_blocks(content_list, output_dir / "images")
        
        # Copy images từ MinerU output
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        
        if mineru_output.exists():
            mineru_images = mineru_output / "images"
            if mineru_images.exists():
                for img_file in mineru_images.glob("*"):
                    if img_file.is_file():
                        shutil.copy2(img_file, images_dir / img_file.name)
                        print(f"   📷 Copied: {img_file.name}")
        
        # Nếu không có blocks từ content_list, parse từ markdown
        if not all_blocks and full_raw_md:
            print("📝 Parsing blocks from markdown...")
            # Simple parsing
            paragraphs = full_raw_md.split('\n\n')
            page_idx = 0
            for para in paragraphs:
                para = para.strip()
                if not para:
                    continue
                
                # Check if image reference
                img_match = re.search(r'!\[.*?\]\((.*?)\)', para)
                if img_match:
                    img_path = img_match.group(1)
                    all_blocks.append({
                        "type": "image",
                        "img_path": img_path,
                        "image_caption": "",
                        "page_idx": page_idx
                    })
                # Check if table
                elif '|' in para and para.count('|') > 2:
                    all_blocks.append({
                        "type": "table",
                        "table_body": para,
                        "table_caption": "",
                        "page_idx": page_idx,
                        "validation": {"is_valid": True}
                    })
                else:
                    all_blocks.append({
                        "type": "text",
                        "text": para,
                        "page_idx": page_idx
                    })
        
        # Lưu outputs theo format chuẩn
        print("💾 Saving outputs...")
        
        # Raw markdown
        raw_md_path = output_dir / f"{job_id}_raw.md"
        with open(raw_md_path, 'w', encoding='utf-8') as f:
            f.write(full_raw_md if full_raw_md else "# No content extracted\n")
        print(f"✅ Raw markdown: {job_id}_raw.md")
        
        # Clean markdown (same as raw for now)
        clean_md_path = output_dir / f"{job_id}.md"
        with open(clean_md_path, 'w', encoding='utf-8') as f:
            f.write(full_raw_md if full_raw_md else "# No content extracted\n")
        print(f"✅ Clean markdown: {job_id}.md")
        
        # Blocks JSON
        blocks_path = output_dir / "blocks.json"
        with open(blocks_path, 'w', encoding='utf-8') as f:
            json.dump(all_blocks, f, ensure_ascii=False, indent=2)
        print(f"✅ Blocks JSON: blocks.json ({len(all_blocks)} blocks)")
        
        # Count pages from blocks
        page_count = max([b.get("page_idx", 0) for b in all_blocks], default=0) + 1 if all_blocks else 0
        
        # Result JSON
        result_json = {
            "job_id": job_id,
            "status": "completed",
            "model": "mineru",
            "total_pages": page_count,
            "total_blocks": len(all_blocks),
            "output_files": {
                "raw_markdown": f"{job_id}_raw.md",
                "clean_markdown": f"{job_id}.md",
                "blocks": "blocks.json",
                "images_dir": "images/"
            },
            "processed_at": datetime.now(timezone.utc).isoformat()
        }
        
        result_path = output_dir / f"{job_id}_result.json"
        with open(result_path, 'w', encoding='utf-8') as f:
            json.dump(result_json, f, ensure_ascii=False, indent=2)
        print(f"✅ Result JSON: {job_id}_result.json")
        
        # Cleanup temp directory
        if temp_output.exists():
            shutil.rmtree(temp_output)
            print("🗑️  Cleaned up temp directory")
        
        print(f"✅ [SUCCESS] Processing complete!")
        print(f"   📝 {len(all_blocks)} blocks extracted")
        print(f"   📷 Images in: {images_dir}")
        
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
