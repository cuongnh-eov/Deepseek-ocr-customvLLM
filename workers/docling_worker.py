#!/usr/bin/env python3
"""
Docling OCR Worker - Chạy trong conda env: vllm_doc
Xử lý OCR bằng Docling + vLLM
Output format giống DeepSeek/MinerU:
- images/ folder với ảnh extract
- {job_id}.md (clean markdown)
- {job_id}_raw.md (raw markdown) 
- blocks.json
- {job_id}_result.json

Note: File này đặt tên docling_worker.py để tránh conflict với package docling
"""

import sys
import json
import os
import shutil
import hashlib
import re
from pathlib import Path
from datetime import datetime, timezone#

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Import common utilities
from workers.common import (
    clean_markdown,
    rename_images_to_standard_format,
    update_markdown_image_paths,
    process_ocr_to_blocks,
    validate_financial_rows,
    parse_html_table,
    save_outputs
)


def main(config_path: str):
    """
    Main worker function cho Docling engine
    
    Args:
        config_path: Đường dẫn tới file config JSON
    """
    # Load config
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    input_path = config['input_path']
    output_dir = config['output_dir']
    job_id = config['job_id']
    
    print(f"🚀 [Docling Worker] Starting...")
    print(f"   Input: {input_path}")
    print(f"   Output: {output_dir}")
    print(f"   Job ID: {job_id}")
    
    try:
        import torch
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.datamodel.base_models import InputFormat
        from docling_core.types.doc.base import ImageRefMode
        
        # Check GPU
        if torch.cuda.is_available():
            print(f"✅ GPU: {torch.cuda.get_device_name(0)}")
        else:
            print("⚠️  GPU not available")
        
        # Create output directories
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        images_dir = output_path / "images"
        images_dir.mkdir(exist_ok=True)
        
        # Initialize Docling converter với cấu hình extract ảnh
        print("📦 Initializing Docling converter with image extraction...")
        
        # Cấu hình pipeline để extract ảnh từ PDF
        pipeline_options = PdfPipelineOptions(
            generate_picture_images=True,   # Extract ảnh từ figures
            generate_page_images=False,     # Không cần ảnh toàn trang
            generate_table_images=False,    # Không cần ảnh bảng
            do_ocr=True,                    # OCR cho text
            do_table_structure=True,        # Parse cấu trúc bảng
            images_scale=2.0,               # Scale ảnh 2x để rõ hơn
        )
        
        # Tạo converter với PDF options
        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
            }
        )
        
        # Convert document
        print("📦 Converting document with Docling...")
        result = converter.convert(input_path)
        
        if not result or not result.document:
            raise RuntimeError("Docling conversion returned empty result")
        
        doc = result.document
        
        # Get original filename for metadata
        original_filename = Path(input_path).name
        
        # ========== 1. EXPORT MARKDOWN WITH IMAGES ==========
        print("📝 Exporting markdown with images...")
        
        # Use temporary artifacts dir then copy to images/
        temp_artifacts = output_path / "temp_artifacts"
        temp_artifacts.mkdir(exist_ok=True)
        
        # Export markdown with referenced images
        raw_md_path = output_path / f"{job_id}_raw.md"
        doc.save_as_markdown(
            filename=str(raw_md_path),
            artifacts_dir=temp_artifacts,
            image_mode=ImageRefMode.REFERENCED,
            escape_html=True,
            escaping_underscores=True
        )
        
        # Read raw markdown
        with open(raw_md_path, 'r', encoding='utf-8') as f:
            raw_markdown = f.read()
        
        print(f"   📄 Raw markdown length: {len(raw_markdown)} chars")
        
        # ========== 2. FIND AND COPY IMAGES ==========
        print("🖼️  Processing images...")
        image_mapping = {}  # old_name -> new_name (e.g. "image_xxx.png" -> "0_0.jpg")
        
        # Find all image files - search in multiple possible locations
        image_extensions = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'}
        all_images = []
        
        # Search locations where docling might save images
        search_paths = [
            temp_artifacts,                          # our temp_artifacts
            output_path / "outputs",                 # docling creates this sometimes
            output_path,                             # root output
        ]
        
        for search_path in search_paths:
            if search_path.exists():
                for img_file in search_path.rglob('*'):
                    if img_file.suffix.lower() in image_extensions:
                        if img_file not in all_images:
                            all_images.append(img_file)
                            print(f"   📷 Found: {img_file}")
        
        # Sort by filename to maintain order
        all_images.sort(key=lambda x: x.name)
        
        print(f"   📊 Total images found: {len(all_images)}")
        
        # Copy with sequential naming: 0_0.jpg, 0_1.jpg, 0_2.jpg, ...
        # page_idx = 0 for all (Docling doesn't provide page info in artifacts)
        page_idx = 0
        for img_idx, img_file in enumerate(all_images):
            # New name format matching DeepSeek: {page}_{idx}.jpg
            new_name = f"{page_idx}_{img_idx}.jpg"
            
            # Copy and convert to JPG
            dest_path = images_dir / new_name
            try:
                from PIL import Image as PILImage
                with PILImage.open(img_file) as img:
                    # Convert to RGB if necessary (for PNG with alpha)
                    if img.mode in ('RGBA', 'P'):
                        img = img.convert('RGB')
                    img.save(dest_path, 'JPEG', quality=95)
                print(f"   ✅ {img_file.name} -> {new_name}")
            except Exception as e:
                print(f"   ⚠️ Error converting {img_file.name}: {e}")
                # Fallback: just copy the file
                shutil.copy2(img_file, dest_path)
            
            # Store mapping for markdown replacement
            image_mapping[img_file.name] = new_name
        
        print(f"   📁 Total images copied: {len(list(images_dir.glob('*')))}")
        
        # Clean up temp artifacts AFTER copying
        if temp_artifacts.exists():
            shutil.rmtree(temp_artifacts, ignore_errors=True)
        
        # Also clean up any outputs subfolder created by docling
        outputs_subfolder = output_path / "outputs"
        if outputs_subfolder.exists():
            shutil.rmtree(outputs_subfolder, ignore_errors=True)
            print(f"   🗑️  Cleaned up: {outputs_subfolder}")
        
        # ========== 3. UPDATE MARKDOWN WITH NEW IMAGE PATHS ==========
        print("📝 Fixing image paths in markdown...")
        md_cleaned = raw_markdown
        
        # Pattern to match all image references in markdown
        # Matches: ![...](path/to/image.png)
        img_pattern = re.compile(r'!\[([^\]]*)\]\(([^)]+)\)')
        
        def replace_image_path(match):
            alt_text = match.group(1)
            old_path = match.group(2)
            
            # Extract filename from path
            old_filename = Path(old_path).name
            
            # Look up new sequential name
            if old_filename in image_mapping:
                new_path = f"images/{image_mapping[old_filename]}"
                return f"![{alt_text}]({new_path})"
            
            return match.group(0)  # Keep original if not found
        
        md_cleaned = img_pattern.sub(replace_image_path, md_cleaned)
        
        # Update raw markdown too
        raw_markdown_updated = img_pattern.sub(replace_image_path, raw_markdown)
        
        # Apply markdown cleaning (convert HTML tables to markdown)
        print("🧹 Cleaning markdown output...")
        md_cleaned = clean_markdown(md_cleaned)  # Using common_utils.clean_markdown
        print(f"   ✅ Cleaned: {len(md_cleaned)} chars")
        
        # Save updated raw markdown
        with open(raw_md_path, 'w', encoding='utf-8') as f:
            f.write(raw_markdown_updated)
        
        # Save clean markdown
        clean_md_path = output_path / f"{job_id}.md"
        with open(clean_md_path, 'w', encoding='utf-8') as f:
            f.write(md_cleaned)
        
        print(f"   📝 Raw MD: {raw_md_path} ({len(raw_markdown_updated)} chars)")
        print(f"   📝 Clean MD: {clean_md_path} ({len(md_cleaned)} chars)")
        
        # ========== 4. EXTRACT BLOCKS FROM MARKDOWN (schema mới) ==========
        print("📦 Extracting blocks from markdown...")
        blocks = process_ocr_to_blocks(md_cleaned)
        
        # Count pages - estimate from blocks
        total_pages = max(1, len(blocks) // 20) if blocks else 1
        
        # ========== 5. BUILD DOCUMENT STRUCTURE (schema mới) ==========
        document = {
            "document": {
                "metadata": {
                    "engine": "Docling",
                    "job_id": job_id,
                    "total_pages": total_pages,
                    "processed_at": datetime.now(timezone.utc).isoformat()
                },
                "content": [
                    {
                        "page_number": 1,
                        "blocks": blocks
                    }
                ]
            }
        }
        
        # ========== 6. SAVE OUTPUTS ==========
        image_count = len(list(images_dir.glob('*')))
        
        saved_files = save_outputs(
            output_dir=output_path,
            job_id=job_id,
            engine="docling",
            raw_md=raw_markdown_updated,
            clean_md=md_cleaned,
            document=document,
            total_pages=total_pages
        )
        
        print(f"\n✅ [Docling Worker] Completed!")
        print(f"   📊 Blocks: {len(blocks)}, Pages: {total_pages}, Images: {image_count}")
        print(f"   📁 Output files:")
        print(f"      - {job_id}.md")
        print(f"      - {job_id}_raw.md")
        print(f"      - {job_id}.json")
        print(f"      - images/ ({image_count} files)")
        
        # Clear GPU cache
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        
        return 0
        
    except Exception as e:
        print(f"❌ [Docling Worker] Error: {e}")
        import traceback
        traceback.print_exc()
        
        # Save error result
        result_path = Path(output_dir) / f"{job_id}_result.json"
        result_data = {
            "status": "failed",
            "engine": "docling",
            "error": str(e)
        }
        with open(result_path, 'w', encoding='utf-8') as f:
            json.dump(result_data, f, ensure_ascii=False, indent=2)
        
        return 1


def extract_blocks_from_document(doc, images_dir: Path, image_mapping: dict) -> list:
    """
    Extract standardized blocks from DoclingDocument
    
    Returns list of blocks with format:
    - type: text/image/table
    - text: content text
    - page_idx: page number
    - img_path: (for images) relative path
    """
    blocks = []
    
    try:
        # Method 1: Use export_to_dict
        if hasattr(doc, 'export_to_dict'):
            doc_dict = doc.export_to_dict()
            
            # Process main body
            if 'main_text' in doc_dict:
                for idx, item in enumerate(doc_dict['main_text']):
                    block = process_dict_item(item, images_dir, image_mapping)
                    if block:
                        blocks.append(block)
            
            # Process texts array if exists
            if 'texts' in doc_dict:
                for item in doc_dict['texts']:
                    block = process_dict_item(item, images_dir, image_mapping)
                    if block:
                        blocks.append(block)
            
            # Process tables if exists
            if 'tables' in doc_dict:
                for table in doc_dict['tables']:
                    block = {
                        "type": "table",
                        "text": table.get('text', ''),
                        "table_body": table.get('data', {}).get('html', table.get('text', '')),
                        "table_caption": table.get('captions', []),
                        "page_idx": table.get('prov', [{}])[0].get('page_no', 0) if table.get('prov') else 0
                    }
                    blocks.append(block)
            
            # Process pictures/figures if exists
            if 'pictures' in doc_dict:
                for pic in doc_dict['pictures']:
                    img_path = get_image_path(pic, images_dir, image_mapping)
                    block = {
                        "type": "image",
                        "img_path": img_path,
                        "image_caption": pic.get('captions', []),
                        "page_idx": pic.get('prov', [{}])[0].get('page_no', 0) if pic.get('prov') else 0
                    }
                    blocks.append(block)
        
        # Method 2: Fallback - parse markdown
        if not blocks:
            blocks = parse_markdown_to_blocks(doc, images_dir, image_mapping)
        
        return blocks
        
    except Exception as e:
        print(f"⚠️  Error extracting blocks: {e}")
        # Fallback: parse markdown
        return parse_markdown_to_blocks(doc, images_dir, image_mapping)


def process_dict_item(item: dict, images_dir: Path, image_mapping: dict) -> dict:
    """Process a single item from docling dict export"""
    try:
        item_type = item.get('type', '').lower()
        
        # Get page number
        prov = item.get('prov', [{}])
        page_idx = prov[0].get('page_no', 0) if prov else 0
        
        # Text types
        if item_type in ['paragraph', 'text', 'section_header', 'heading', 'title', 'caption']:
            text = item.get('text', '').strip()
            if text:
                return {
                    "type": "text",
                    "text": text,
                    "page_idx": page_idx
                }
        
        # Table
        elif item_type == 'table':
            return {
                "type": "table", 
                "text": item.get('text', ''),
                "table_body": item.get('data', {}).get('html', item.get('text', '')),
                "table_caption": item.get('captions', []),
                "page_idx": page_idx
            }
        
        # Image/Figure
        elif item_type in ['picture', 'figure', 'image']:
            img_path = get_image_path(item, images_dir, image_mapping)
            return {
                "type": "image",
                "img_path": img_path,
                "image_caption": item.get('captions', []),
                "page_idx": page_idx
            }
        
        # List item
        elif item_type in ['list_item', 'list']:
            text = item.get('text', '').strip()
            if text:
                return {
                    "type": "text",
                    "text": text,
                    "page_idx": page_idx
                }
        
        return None
        
    except Exception:
        return None


def get_image_path(item: dict, images_dir: Path, image_mapping: dict) -> str:
    """Get image path from item, using hash mapping"""
    # Try to find original image reference
    img_ref = item.get('image', {}).get('uri', '')
    if not img_ref:
        img_ref = item.get('uri', '')
    
    # If we have the original name, use mapping
    for old_name, new_name in image_mapping.items():
        if old_name in img_ref:
            return f"images/{new_name}"
    
    # Try to find any matching image in our images dir
    if images_dir.exists():
        images = list(images_dir.glob('*'))
        if images:
            return f"images/{images[0].name}"
    
    return ""


def parse_markdown_to_blocks(doc, images_dir: Path, image_mapping: dict) -> list:
    """Parse markdown text to blocks as fallback"""
    blocks = []
    
    try:
        # Get markdown text
        if hasattr(doc, 'export_to_markdown'):
            markdown_text = doc.export_to_markdown()
        else:
            markdown_text = str(doc)
        
        page_idx = 0
        lines = markdown_text.split('\n')
        
        current_table = []
        in_table = False
        
        for line in lines:
            stripped = line.strip()
            
            if not stripped:
                continue
            
            # Table detection
            if stripped.startswith('|'):
                if not in_table:
                    in_table = True
                    current_table = []
                current_table.append(stripped)
            else:
                # Flush table
                if in_table and current_table:
                    table_text = '\n'.join(current_table)
                    blocks.append({
                        "type": "table",
                        "text": table_text,
                        "table_body": table_text,
                        "table_caption": [],
                        "page_idx": page_idx
                    })
                    current_table = []
                    in_table = False
                
                # Image reference
                if stripped.startswith('!['):
                    # Extract image path from ![...](path)
                    match = re.search(r'!\[.*?\]\((.*?)\)', stripped)
                    if match:
                        img_path = match.group(1)
                        # Update path if in mapping
                        for old_name, new_name in image_mapping.items():
                            if old_name in img_path:
                                img_path = f"images/{new_name}"
                                break
                        
                        blocks.append({
                            "type": "image",
                            "img_path": img_path,
                            "image_caption": [],
                            "page_idx": page_idx
                        })
                
                # Heading
                elif stripped.startswith('#'):
                    text = stripped.lstrip('#').strip()
                    if text:
                        blocks.append({
                            "type": "text",
                            "text": text,
                            "page_idx": page_idx
                        })
                
                # Page break
                elif stripped == '---' or stripped == '***':
                    page_idx += 1
                
                # Regular text
                elif stripped and not stripped.startswith('!['):
                    blocks.append({
                        "type": "text",
                        "text": stripped,
                        "page_idx": page_idx
                    })
        
        # Flush remaining table
        if in_table and current_table:
            table_text = '\n'.join(current_table)
            blocks.append({
                "type": "table",
                "text": table_text,
                "table_body": table_text,
                "table_caption": [],
                "page_idx": page_idx
            })
        
        return blocks
        
    except Exception as e:
        print(f"⚠️  Error parsing markdown: {e}")
        return []


def parse_markdown_to_blocks_simple(markdown_text: str, image_mapping: dict) -> list:
    """
    Parse markdown text to blocks - simple version matching MinerU format
    
    Returns list of blocks with format:
    - type: text/image/table
    - text: content (for text/table)
    - img_path: (for images)
    - image_caption: (for images)
    - page_idx: page number
    """
    blocks = []
    page_idx = 0
    
    lines = markdown_text.split('\n')
    current_text = []
    current_table = []
    in_table = False
    
    def flush_text():
        nonlocal current_text
        if current_text:
            text = ' '.join(current_text).strip()
            if text:
                blocks.append({
                    "type": "text",
                    "text": text,
                    "page_idx": page_idx
                })
            current_text = []
    
    def flush_table():
        nonlocal current_table, in_table
        if current_table:
            table_text = '\n'.join(current_table)
            blocks.append({
                "type": "table",
                "text": table_text,
                "table_body": table_text,
                "table_caption": "",
                "page_idx": page_idx
            })
            current_table = []
            in_table = False
    
    for line in lines:
        stripped = line.strip()
        
        # Empty line - flush current text
        if not stripped:
            if not in_table:
                flush_text()
            continue
        
        # Table detection
        if stripped.startswith('|'):
            if not in_table:
                flush_text()
                in_table = True
                current_table = []
            current_table.append(stripped)
            continue
        else:
            if in_table:
                flush_table()
        
        # Image reference ![...](path)
        if stripped.startswith('!['):
            flush_text()
            match = re.search(r'!\[.*?\]\((.*?)\)', stripped)
            if match:
                img_path = match.group(1)
                blocks.append({
                    "type": "image",
                    "img_path": img_path,
                    "image_caption": "",
                    "page_idx": page_idx
                })
            continue
        
        # Heading - treat as text block
        if stripped.startswith('#'):
            flush_text()
            text = stripped.lstrip('#').strip()
            if text:
                blocks.append({
                    "type": "text",
                    "text": text,
                    "page_idx": page_idx
                })
            continue
        
        # Page break
        if stripped == '---' or stripped == '***' or stripped == '___':
            flush_text()
            page_idx += 1
            continue
        
        # Regular text - accumulate
        current_text.append(stripped)
    
    # Flush remaining content
    flush_text()
    flush_table()
    
    return blocks


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python worker_docling.py <config_json_path>")
        sys.exit(1)
    
    config_path = sys.argv[1]
    exit_code = main(config_path)
    sys.exit(exit_code)
