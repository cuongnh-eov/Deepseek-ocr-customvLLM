#!/usr/bin/env python3
"""
Common utilities for all OCR workers (DeepSeek, Docling, MinerU)
Chứa các hàm xử lý chung để tránh duplicate code

Schema output chuẩn:
{
  "document": {
    "metadata": {"engine": "...", "job_id": "...", ...},
    "content": [
      {
        "page_number": 1,
        "blocks": [
          {"type": "paragraph", "text": "..."},
          {"type": "heading", "level": 1, "text": "..."},
          {"type": "image", "source": "..."},
          {"type": "table", "table_id": "tbl_01", "rows": [[...]], "validation": "..."}
        ]
      }
    ]
  }
}
"""

import os
import re
import json
import shutil
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional


# =============================================================================
# TEXT PROCESSING UTILITIES
# =============================================================================

def apply_regex_heuristics(text: str) -> str:
    """
    Áp dụng các regex heuristics để làm sạch text
    - Tách ngày tháng
    - Tách số dính chữ
    """
    if not text or not text.strip():
        return text
    
    date_pattern = r"(\d{1,2}/\d{1,2}/\d{4})"
    match = re.search(date_pattern, text)
    if match:
        start, end = match.span()
        prefix = text[:start].strip()
        date_val = match.group(1)
        suffix = text[end:].strip()
        
        parts = []
        if prefix: parts.append(prefix)
        parts.append(date_val)
        if suffix: parts.append(suffix)
        return " | ".join(parts)
    
    # Tách số dính chữ an toàn
    return re.sub(r'([a-zA-Z])(\d)', r'\1 | \2', text)


def validate_financial_rows(rows: list) -> str:
    """
    Validate bảng tài chính - kiểm tra tổng cộng có khớp không
    
    Returns:
        - "High" nếu bảng hợp lệ
        - "Low Confidence Table (Column Shift Detected)" nếu phát hiện lỗi
        - "Indeterminate" nếu không thể xác định
    """
    try:
        data_values = []
        total_value = 0
        has_total_row = False

        for row in rows:
            row_str = " ".join(row).replace('.', '').replace(',', '')
            nums = re.findall(r'[-+]?\d+', row_str)
            
            if not nums: 
                continue
            
            current_val = int(nums[-1])

            if any(kw in row_str.lower() for kw in ["cộng", "tổng cộng", "total"]):
                total_value = current_val
                has_total_row = True
            else:
                data_values.append(current_val)

        if has_total_row and data_values:
            calculated_sum = sum(data_values)
            if abs(calculated_sum - total_value) > 2:
                return "Low Confidence Table (Column Shift Detected)"
        
        return "High"
    except (ValueError, IndexError, Exception):
        return "Indeterminate"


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
# MAIN OCR TO BLOCKS PROCESSING (Schema từ b.py)
# =============================================================================

def process_ocr_to_blocks(markdown_text: str, page_idx: int = 0) -> List[Dict[str, Any]]:
    """
    Parse markdown text thành blocks theo schema chuẩn (từ b.py)
    
    Block types:
    - {"type": "paragraph", "text": "..."}
    - {"type": "heading", "level": 1, "text": "..."}
    - {"type": "image", "source": "..."}
    - {"type": "table", "table_id": "tbl_01", "rows": [[...]], "validation": "..."}
    
    Args:
        markdown_text: Nội dung markdown
        page_idx: Index của page hiện tại (để tạo table_id unique)
        
    Returns:
        List of blocks
    """
    blocks = []
    lines = markdown_text.strip().split('\n')
    
    in_markdown_table = False
    current_markdown_lines = []
    table_id_counter = 1
    current_paragraph = ""
    
    def finalize_paragraph():
        nonlocal current_paragraph
        if current_paragraph.strip():
            processed_text = apply_regex_heuristics(current_paragraph.strip())
            blocks.append({"type": "paragraph", "text": processed_text})
            current_paragraph = ""
            
    def finalize_markdown_table():
        nonlocal in_markdown_table, current_markdown_lines, table_id_counter
        if current_markdown_lines:
            try:
                data_rows = [
                    line.strip('|').split('|') 
                    for line in current_markdown_lines 
                    if not line.strip().startswith('|---|') and not re.match(r'^\|[-:| ]+\|$', line.strip())
                ]
                cleaned_rows = [[cell.strip() for cell in row] for row in data_rows]
                
                if len(cleaned_rows) >= 1:
                    val_result = validate_financial_rows(cleaned_rows)
                    blocks.append({
                        "type": "table",
                        "table_id": f"tbl_{table_id_counter:02d}",
                        "rows": cleaned_rows,
                        "validation": val_result
                    })
                    table_id_counter += 1
            except Exception:
                finalize_paragraph()
                blocks.append({"type": "paragraph", "text": "\n".join(current_markdown_lines)})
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
                "text": heading_match.group(2).strip()
            })
            continue
            
        # 2. HTML Table
        if re.search(r'<table', line_stripped, re.IGNORECASE):
            finalize_markdown_table()
            finalize_paragraph()
            try:
                table_rows = parse_html_table(line_stripped)
                if table_rows:
                    val_result = validate_financial_rows(table_rows)
                    blocks.append({
                        "type": "table", 
                        "table_id": f"tbl_{table_id_counter:02d}", 
                        "rows": table_rows, 
                        "validation": val_result
                    })
                    table_id_counter += 1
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
        image_match = re.match(r'^!\[.*?\]\((.*?)\)', line_stripped)
        if image_match:
            finalize_markdown_table()
            finalize_paragraph()
            blocks.append({"type": "image", "source": image_match.group(1).strip()})
            continue

        # 6. Regular text -> append to paragraph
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
    images_base_path: str = ""
) -> Dict[str, Any]:
    """
    Process multiple pages markdown thành document structure hoàn chỉnh
    
    Args:
        pages_markdown: List of markdown strings, mỗi phần tử là 1 page
        engine: Tên engine (deepseek, mineru, docling)
        job_id: Job ID
        images_base_path: Base path cho images (e.g., "./job_id/images/")
        
    Returns:
        Document dict theo schema chuẩn
    """
    content = []
    
    for page_num, page_md in enumerate(pages_markdown, start=1):
        if not page_md or not page_md.strip():
            continue
            
        blocks = process_ocr_to_blocks(page_md, page_idx=page_num - 1)
        
        # Update image paths if base path provided
        if images_base_path:
            for block in blocks:
                if block.get("type") == "image" and "source" in block:
                    # Ensure path starts with base path
                    source = block["source"]
                    if not source.startswith(images_base_path):
                        filename = os.path.basename(source)
                        block["source"] = f"{images_base_path}{filename}"
        
        content.append({
            "page_number": page_num,
            "blocks": blocks
        })
    
    return {
        "document": {
            "metadata": {
                "engine": engine,
                "job_id": job_id,
                "total_pages": len(content),
                "processed_at": datetime.now(timezone.utc).isoformat()
            },
            "content": content
        }
    }


def process_single_markdown_to_document(
    markdown_text: str,
    engine: str,
    job_id: str,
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
    
    return process_pages_to_document(pages, engine, job_id, images_base_path)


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
    Lưu outputs theo format chuẩn cho tất cả workers
    
    Files created:
    - {job_id}_raw.md
    - {job_id}.md
    - {job_id}.json (document structure)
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
    
    # Document JSON (schema chuẩn)
    doc_path = output_dir / f"{job_id}.json"
    with open(doc_path, 'w', encoding='utf-8') as f:
        json.dump(document, f, ensure_ascii=False, indent=2)
    
    # Count blocks
    total_blocks = sum(
        len(page.get("blocks", []))
        for page in document.get("document", {}).get("content", [])
    )
    
    # Result JSON (metadata)
    result_json = {
        "job_id": job_id,
        "status": "completed",
        "engine": engine,
        "total_pages": total_pages or len(document.get("document", {}).get("content", [])),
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
