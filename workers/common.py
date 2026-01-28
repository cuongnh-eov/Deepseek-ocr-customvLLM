#!/usr/bin/env python3
"""
Common utilities for all OCR workers (DeepSeek, Docling, MinerU)
Chứa các hàm xử lý chung để tránh duplicate code

Schema output chuẩn MỚI:
{
  "document_id": "uuid",
  "file_name": "document.pdf",
  "total_pages": 10,
  "content": [
    {"type": "heading", "text": "...", "level": 1, "page_idx": 0},
    {"type": "paragraph", "text": "...", "page_idx": 0},
    {"type": "image", "img_path": "images/0_0.jpg", "caption": [...], "footnote": [...], "page_idx": 0},
    {"type": "table", "table_body": "| A | B |...", "table_caption": [...], "table_footnote": [...], "page_idx": 0}
  ]
}
"""
#
import os
import re
import json
import shutil
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

# Import shared utilities từ app/utils/utils.py để tránh duplicate
from app.utils.utils import apply_regex_heuristics, validate_financial_rows


# =============================================================================
# MARKDOWN CLEANING
# =============================================================================

def clean_markdown(text: str) -> str:
    """
    Làm sạch markdown output
    - Chuẩn hóa spacing và newlines
    - Fix LaTeX symbols
    - Chuẩn hóa image paths
    
    Note: KHÔNG convert HTML tables ở đây - để cho process_ocr_to_blocks xử lý
    """
    if not text:
        return ""
    
    # 1. Remove special tokens
    text = text.replace("<｜end▁of▁sentence｜>", "")
    text = text.replace("<|endoftext|>", "")
    
    # 2. Fix LaTeX symbols
    text = text.replace("\\coloneqq", ":=")
    text = text.replace("\\eqqcolon", "=:")
    
    # 3. Normalize newlines (max 2 consecutive)
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    # 4. Normalize spaces
    lines = text.split('\n')
    cleaned_lines = []
    for line in lines:
        cleaned_lines.append(re.sub(r'[ \t]{2,}', ' ', line).rstrip())
    text = '\n'.join(cleaned_lines)
    
    # 5. Clean up heading spacing
    text = re.sub(r'\n(#+)', r'\n\n\1', text)
    text = re.sub(r'(#+[^\n]+)\n([^#\n])', r'\1\n\n\2', text)
    
    # 6. Normalize image paths to images/{filename}
    def normalize_img_path(match):
        alt = match.group(1)
        path = match.group(2)
        filename = os.path.basename(path)
        if not path.startswith('images/'):
            return f'![{alt}](images/{filename})'
        return match.group(0)
    
    text = re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', normalize_img_path, text)
    
    return text.strip()


# =============================================================================
# HTML TABLE PARSING
# =============================================================================

def parse_html_table(html_string: str) -> List[List[str]]:
    """
    Phân tích HTML Table thành List[List[str]]
    <table><tr><td>A</td><td>B</td></tr>...</table> -> [["A", "B"], ...]
    """
    rows = []
    row_matches = re.findall(r'<tr.*?>(.*?)</tr>', html_string, re.IGNORECASE | re.DOTALL)
    
    for row_content in row_matches:
        cell_matches = re.findall(r'<td.*?>(.*?)</td>', row_content, re.IGNORECASE | re.DOTALL)
        cleaned_cells = [cell.strip() for cell in cell_matches]
        if cleaned_cells:  # Only add non-empty rows
            rows.append(cleaned_cells)
        
    return rows


def convert_html_table_to_markdown(html_string: str) -> str:
    """
    Convert HTML table thành markdown table format
    
    Input: <table><tr><td>A</td><td>B</td></tr></table>
    Output: |A|B|
    """
    if not html_string or '<table' not in html_string.lower():
        return html_string
    
    try:
        rows = parse_html_table(html_string)
        if not rows:
            return html_string
        
        md_rows = []
        for row in rows:
            if row:
                md_row = '|' + '|'.join(row) + '|'
                md_rows.append(md_row)
        
        return '\n'.join(md_rows) if md_rows else html_string
    except Exception:
        return html_string


# =============================================================================
# IMAGE UTILITIES
# =============================================================================

def rename_images_to_standard_format(
    source_dir: Path, 
    dest_dir: Path, 
    page_mapping: Optional[Dict[str, int]] = None
) -> Dict[str, str]:
    """
    Rename và copy images từ source sang dest với format chuẩn {page}_{idx}.jpg
    
    Returns:
        Dict mapping tên cũ -> tên mới
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    rename_map = {}
    
    if not source_dir.exists():
        return rename_map
    
    image_files = sorted([
        f for f in source_dir.iterdir() 
        if f.is_file() and f.suffix.lower() in ['.jpg', '.jpeg', '.png', '.gif', '.webp']
    ])
    
    page_images = {}
    
    for img_file in image_files:
        name = img_file.stem.lower()
        page_idx = 0
        
        page_match = re.search(r'(?:page[_-]?|p[_-]?)(\d+)', name, re.IGNORECASE)
        if page_match:
            page_idx = int(page_match.group(1))
        elif page_mapping and img_file.name in page_mapping:
            page_idx = page_mapping[img_file.name]
        
        if page_idx not in page_images:
            page_images[page_idx] = []
        page_images[page_idx].append(img_file)
    
    for page_idx in sorted(page_images.keys()):
        for img_idx, img_file in enumerate(page_images[page_idx]):
            new_name = f"{page_idx}_{img_idx}.jpg"
            dest_path = dest_dir / new_name
            
            if img_file.suffix.lower() in ['.jpg', '.jpeg']:
                shutil.copy2(img_file, dest_path)
            else:
                try:
                    from PIL import Image
                    img = Image.open(img_file)
                    if img.mode in ('RGBA', 'LA', 'P'):
                        img = img.convert('RGB')
                    img.save(dest_path, 'JPEG', quality=95)
                except Exception:
                    shutil.copy2(img_file, dest_path)
            
            rename_map[img_file.name] = new_name
    
    return rename_map


def update_markdown_image_paths(markdown: str, rename_map: Dict[str, str]) -> str:
    """
    Cập nhật image paths trong markdown theo rename_map
    """
    def replace_img_path(match):
        alt = match.group(1)
        path = match.group(2)
        filename = os.path.basename(path)
        
        if filename in rename_map:
            new_filename = rename_map[filename]
            return f'![{alt}](images/{new_filename})'
        return match.group(0)
    
    return re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', replace_img_path, markdown)


# =============================================================================
# MAIN OCR TO BLOCKS PROCESSING (Schema mới)
# =============================================================================

def process_ocr_to_blocks(markdown_text: str, page_idx: int = 0, job_id: str = "") -> List[Dict[str, Any]]:
    """
    Parse markdown text thành blocks theo schema chuẩn MỚI
    
    Args:
        markdown_text: Markdown content to parse
        page_idx: Current page index
        job_id: Job ID để xây dựng full image path (ocr-results/{job_id}/images/...)
    
    Block types:
    - {"type": "paragraph", "text": "...", "page_idx": N}
    - {"type": "heading", "level": 1, "text": "...", "page_idx": N}
    - {"type": "image", "img_path": "...", "caption": [...], "footnote": [...], "page_idx": N}
    - {"type": "table", "table_body": "| A | B |...", "table_caption": [...], "table_footnote": [...], "page_idx": N}
    """
    blocks = []
    lines = markdown_text.strip().split('\n')
    
    in_markdown_table = False
    current_markdown_lines = []
    current_paragraph = ""
    current_caption = []
    current_footnote = []
    image_counter = 0
    
    def finalize_paragraph():
        nonlocal current_paragraph
        if current_paragraph.strip():
            processed_text = apply_regex_heuristics(current_paragraph.strip())
            blocks.append({
                "type": "paragraph", 
                "text": processed_text,
                "page_idx": page_idx
            })
            current_paragraph = ""
            
    def finalize_markdown_table():
        nonlocal in_markdown_table, current_markdown_lines, current_caption, current_footnote
        if current_markdown_lines:
            try:
                # Giữ nguyên markdown table body
                table_body = "\n".join(current_markdown_lines)
                
                blocks.append({
                    "type": "table",
                    "table_body": table_body,
                    "table_caption": current_caption if current_caption else [],
                    "table_footnote": current_footnote if current_footnote else [],
                    "page_idx": page_idx
                })
                current_caption = []
                current_footnote = []
            except Exception:
                blocks.append({
                    "type": "paragraph",
                    "text": "\n".join(current_markdown_lines),
                    "page_idx": page_idx
                })
        in_markdown_table = False
        current_markdown_lines = []
    
    for line in lines:
        line_stripped = line.strip()
        
        # 1. Heading
        heading_match = re.match(r'^(#+)\s*(.*)', line_stripped)
        if heading_match:
            finalize_markdown_table()
            finalize_paragraph()
            blocks.append({
                "type": "heading", 
                "level": len(heading_match.group(1)), 
                "text": heading_match.group(2).strip(),
                "page_idx": page_idx
            })
            continue
            
        # 2. HTML Table -> convert to markdown
        if re.search(r'<table', line_stripped, re.IGNORECASE):
            finalize_markdown_table()
            finalize_paragraph()
            try:
                table_body = convert_html_table_to_markdown(line_stripped)
                if table_body and table_body != line_stripped:
                    blocks.append({
                        "type": "table",
                        "table_body": table_body,
                        "table_caption": current_caption if current_caption else [],
                        "table_footnote": current_footnote if current_footnote else [],
                        "page_idx": page_idx
                    })
                    current_caption = []
                    current_footnote = []
                else:
                    current_paragraph = line_stripped
                    finalize_paragraph()
            except Exception:
                current_paragraph = line_stripped
                finalize_paragraph()
            continue

        # 3. Markdown Table (starts with |)
        if line_stripped.startswith('|'):
            if not in_markdown_table:
                finalize_paragraph()
                in_markdown_table = True
            current_markdown_lines.append(line_stripped)
            continue
        
        # Empty line after markdown table -> finalize it
        if in_markdown_table and not line_stripped:
            finalize_markdown_table()
            continue
            
        # 4. Empty line -> finalize paragraph
        if not line_stripped:
            if current_paragraph:
                finalize_paragraph()
            continue
            
        # 5. Image
        image_match = re.match(r'^!\[([^\]]*)\]\((.*?)\)', line_stripped)
        if image_match:
            finalize_markdown_table()
            finalize_paragraph()
            img_path = image_match.group(2).strip()
            
            # Normalize path with job_id prefix
            if not img_path.startswith('ocr-results/'):
                ext = img_path.split('.')[-1] if '.' in img_path else 'jpg'
                # Build path: ocr-results/{job_id}/images/{page}_{counter}.ext
                if job_id:
                    img_path = f"ocr-results/{job_id}/images/{page_idx}_{image_counter}.{ext}"
                else:
                    img_path = f"images/{page_idx}_{image_counter}.{ext}"
            
            blocks.append({
                "type": "image",
                "img_path": img_path,
                "caption": current_caption if current_caption else [],
                "footnote": current_footnote if current_footnote else [],
                "page_idx": page_idx
            })
            current_caption = []
            current_footnote = []
            image_counter += 1
            continue
        
        # 6. Caption detection
        caption_match = re.match(r'^(Hình|Figure|Bảng|Table|Fig\.|Tbl\.)\s*\d*[:.]*\s*(.*)', line_stripped, re.IGNORECASE)
        if caption_match:
            current_caption.append(line_stripped)
            continue
        
        # 7. Footnote detection
        footnote_match = re.match(r'^[\^*†‡§¶]+\s*(.*)', line_stripped)
        if footnote_match:
            current_footnote.append(line_stripped)
            continue

        # 8. Regular text -> append to paragraph
        if not in_markdown_table:
            current_paragraph = (current_paragraph + " " + line_stripped) if current_paragraph else line_stripped
        else:
            finalize_markdown_table()
            current_paragraph = line_stripped
            
    # Finalize remaining
    finalize_markdown_table()
    finalize_paragraph()
    
    return blocks


def process_pages_to_document(
    pages_markdown: List[str],
    engine: str,
    job_id: str,
    file_name: str = "",
    images_base_path: str = ""
) -> Dict[str, Any]:
    """
    Process multiple pages markdown thành document structure theo schema mới
    
    Output:
    {
        "document_id": "uuid",
        "file_name": "document.pdf",
        "total_pages": 10,
        "content": [blocks...]
    }
    """
    content = []
    
    for page_num, page_md in enumerate(pages_markdown, start=1):
        if not page_md or not page_md.strip():
            continue
            
        blocks = process_ocr_to_blocks(page_md, page_idx=page_num - 1, job_id=job_id)
        
        # Update image paths if base path provided
        if images_base_path:
            for block in blocks:
                if block.get("type") == "image" and "img_path" in block:
                    source = block["img_path"]
                    if not source.startswith(images_base_path):
                        filename = os.path.basename(source)
                        block["img_path"] = f"{images_base_path}{filename}"
        
        content.extend(blocks)  # Flatten all blocks into content array
    
    return {
        "document_id": job_id,
        "file_name": file_name,
        "total_pages": len(pages_markdown),
        "content": content
    }


def process_single_markdown_to_document(
    markdown_text: str,
    engine: str,
    job_id: str,
    file_name: str = "",
    images_base_path: str = ""
) -> Dict[str, Any]:
    """
    Process single markdown (không chia page) thành document structure
    
    Sử dụng page markers (--- hoặc \\newpage) để chia pages nếu có
    """
    # Try to split by page markers
    page_markers = [
        r'\n---\s*\n',  # Horizontal rule
        r'\\newpage',   # LaTeX newpage
        r'<--- page split --->',  # Custom marker
        r'---page---',  # Custom marker
    ]
    
    pages = [markdown_text]
    for marker in page_markers:
        if re.search(marker, markdown_text, re.IGNORECASE):
            pages = re.split(marker, markdown_text, flags=re.IGNORECASE)
            break
    
    # Filter empty pages
    pages = [p.strip() for p in pages if p.strip()]
    
    if not pages:
        pages = [markdown_text]
    
    return process_pages_to_document(pages, engine, job_id, file_name, images_base_path)


# =============================================================================
# OUTPUT SAVING
# =============================================================================

def save_outputs(
    output_dir: Path,
    job_id: str,
    engine: str,
    raw_md: str,
    clean_md: str,
    document: Dict[str, Any],
    total_pages: int = 0
) -> Dict[str, str]:
    """
    Lưu outputs theo format chuẩn MỚI cho tất cả workers
    
    Files created:
    - {job_id}_raw.md
    - {job_id}.md
    - {job_id}.json (document structure theo schema mới)
    - {job_id}_result.json (metadata)
    
    Returns:
        Dict với paths của các files đã tạo
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Raw markdown
    raw_md_path = output_dir / f"{job_id}_raw.md"
    with open(raw_md_path, 'w', encoding='utf-8') as f:
        f.write(raw_md if raw_md else "# No content extracted\n")
    
    # Clean markdown
    clean_md_path = output_dir / f"{job_id}.md"
    with open(clean_md_path, 'w', encoding='utf-8') as f:
        f.write(clean_md if clean_md else "# No content extracted\n")
    
    # Document JSON (schema mới)
    doc_path = output_dir / f"{job_id}.json"
    with open(doc_path, 'w', encoding='utf-8') as f:
        json.dump(document, f, ensure_ascii=False, indent=2)
    
    # Count blocks từ content array
    total_blocks = len(document.get("content", []))
    
    # Result JSON (metadata)
    result_json = {
        "job_id": job_id,
        "status": "completed",
        "engine": engine,
        "total_pages": total_pages or document.get("total_pages", 1),
        "total_blocks": total_blocks,
        "output_files": {
            "raw_markdown": f"{job_id}_raw.md",
            "clean_markdown": f"{job_id}.md",
            "document": f"{job_id}.json",
            "images_dir": "images/"
        },
        "processed_at": datetime.now(timezone.utc).isoformat()
    }
    
    result_path = output_dir / f"{job_id}_result.json"
    with open(result_path, 'w', encoding='utf-8') as f:
        json.dump(result_json, f, ensure_ascii=False, indent=2)
    
    return {
        "raw_md": str(raw_md_path),
        "clean_md": str(clean_md_path),
        "document": str(doc_path),
        "result": str(result_path)
    }
