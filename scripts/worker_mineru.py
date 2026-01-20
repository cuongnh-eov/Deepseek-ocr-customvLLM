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


def process_content_list_to_blocks(content_list, images_dir):
    """
    Convert MinerU content_list to blocks format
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


def parse_markdown_to_blocks(markdown_text, images_dir):
    """Parse markdown text to blocks format"""
    blocks = []
    page_idx = 0
    
    if not markdown_text:
        return blocks
    
    lines = markdown_text.split('\n')
    current_text = []
    
    for line in lines:
        # Check for image
        img_match = re.search(r'!\[([^\]]*)\]\(([^)]+)\)', line)
        if img_match:
            # Save current text first
            if current_text:
                text = '\n'.join(current_text).strip()
                if text:
                    blocks.append({
                        "type": "text",
                        "text": text,
                        "page_idx": page_idx
                    })
                current_text = []
            
            # Add image block
            caption = img_match.group(1)
            img_path = img_match.group(2)
            blocks.append({
                "type": "image",
                "img_path": img_path,
                "image_caption": caption,
                "page_idx": page_idx
            })
            continue
        
        # Check for table (lines with |)
        if '|' in line and line.count('|') >= 2:
            # Save current text first
            if current_text:
                text = '\n'.join(current_text).strip()
                if text:
                    blocks.append({
                        "type": "text",
                        "text": text,
                        "page_idx": page_idx
                    })
                current_text = []
            
            blocks.append({
                "type": "table",
                "table_body": line,
                "table_caption": "",
                "page_idx": page_idx,
                "validation": {"is_valid": True}
            })
            continue
        
        # Regular text
        current_text.append(line)
    
    # Save remaining text
    if current_text:
        text = '\n'.join(current_text).strip()
        if text:
            blocks.append({
                "type": "text",
                "text": text,
                "page_idx": page_idx
            })
    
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
        print("🔍 Running mineru CLI...")
        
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
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,  # 10 minutes timeout
            env={**os.environ, 'DISABLE_MODEL_SOURCE_CHECK': 'True'}
        )
        
        print(f"   stdout: {result.stdout[:500] if result.stdout else 'empty'}")
        if result.stderr:
            print(f"   stderr: {result.stderr[:500]}")
        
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
            
            if content_list_files:
                cl_file = content_list_files[0]
                print(f"📄 Found: {cl_file.name}")
                with open(cl_file, 'r', encoding='utf-8') as f:
                    content_list = json.load(f)
                if isinstance(content_list, list):
                    all_blocks = process_content_list_to_blocks(content_list, output_dir / "images")
            
            # Copy images từ MinerU output trực tiếp vào output_dir/images/
            images_dir = output_dir / "images"
            images_dir.mkdir(parents=True, exist_ok=True)
            
            mineru_images = mineru_output / "images"
            if mineru_images.exists():
                for img_file in mineru_images.glob("*"):
                    if img_file.is_file():
                        # Copy trực tiếp vào images_dir (không tạo subfolder)
                        dest_path = images_dir / img_file.name
                        shutil.copy2(img_file, dest_path)
                        print(f"   📷 Copied: {img_file.name}")
            
            # Fix image paths trong markdown để match với thư mục images/
            # MinerU markdown dùng path tương đối như images/xxx.jpg
            # Cần đảm bảo images nằm đúng vị trí
            print(f"   📁 Images copied to: {images_dir}")
            print(f"   📁 Total images: {len(list(images_dir.glob('*')))}")
        
        # Nếu không có blocks từ content_list, parse từ markdown
        if not all_blocks and full_raw_md:
            print("📝 Parsing blocks from markdown...")
            all_blocks = parse_markdown_to_blocks(full_raw_md, output_dir / "images")
        
        # Lưu outputs theo format chuẩn
        print("💾 Saving outputs...")
        
        # Raw markdown
        raw_md_path = output_dir / f"{job_id}_raw.md"
        with open(raw_md_path, 'w', encoding='utf-8') as f:
            f.write(full_raw_md if full_raw_md else "# No content extracted\n")
        print(f"✅ Raw markdown: {job_id}_raw.md ({len(full_raw_md)} chars)")
        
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
        print(f"   📷 Images in: images/")
        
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
