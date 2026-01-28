import re
import os
import json
from datetime import datetime, timezone
from typing import List, Dict, Any

def parse_html_table(html_string: str) -> List[List[str]]:
    """
    Hàm phụ trợ: Phân tích một chuỗi HTML Table đơn giản
    (<table><tr><td>...</td></tr>...</table>) thành List[List[str]].
    """
    rows = []
    
    # Sử dụng non-greedy regex để tìm tất cả các hàng (<tr>...</tr>)
    row_matches = re.findall(r'<tr.*?>(.*?)</tr>', html_string, re.IGNORECASE | re.DOTALL)
    
    for row_content in row_matches:
        # Sử dụng non-greedy regex để tìm tất cả các ô (<td>...</td>) trong hàng
        cell_matches = re.findall(r'<td.*?>(.*?)</td>', row_content, re.IGNORECASE | re.DOTALL)
        
        # Làm sạch và thêm vào hàng
        cleaned_cells = [cell.strip() for cell in cell_matches]
        rows.append(cleaned_cells)
        
    return rows


def convert_html_table_to_markdown(html_string: str) -> str:
    """Convert HTML table to markdown format"""
    rows = parse_html_table(html_string)
    if not rows:
        return ""
    
    md_lines = []
    # Header row
    if rows:
        md_lines.append("| " + " | ".join(rows[0]) + " |")
        # Separator
        md_lines.append("| " + " | ".join(["---"] * len(rows[0])) + " |")
        # Data rows
        for row in rows[1:]:
            while len(row) < len(rows[0]):
                row.append("")
            md_lines.append("| " + " | ".join(row) + " |")
    
    return "\n".join(md_lines)


from app.utils.utils import apply_regex_heuristics, validate_financial_rows

def process_ocr_to_blocks(markdown_text: str, page_idx: int = 0, job_id: str = "") -> List[Dict[str, Any]]:
    """
    Parse markdown text thành blocks theo schema chuẩn MỚI.
    
    Args:
        markdown_text: Markdown content to parse
        page_idx: Current page index
        job_id: Job ID để xây dựng full image path (ocr-results/{job_id}/images/...)
    
    Block types:
    - {"type": "paragraph", "text": "...", "page_idx": N}
    - {"type": "heading", "level": 1, "text": "...", "page_idx": N}
    - {"type": "image", "img_path": "...", "caption": ["..."], "footnote": ["..."], "page_idx": N}
    - {"type": "table", "table_body": "| A | B |...", "table_caption": ["..."], "table_footnote": ["..."], "page_idx": N}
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
            
        # 2. HTML Table - convert to markdown
        if re.search(r'<table', line_stripped, re.IGNORECASE):
            finalize_markdown_table()
            finalize_paragraph()
            try:
                table_body = convert_html_table_to_markdown(line_stripped)
                if table_body:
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
        
        # Empty line after markdown table
        if in_markdown_table and not line_stripped:
            finalize_markdown_table()
            continue
            
        # 4. Empty line
        if not line_stripped:
            if current_paragraph:
                finalize_paragraph()
            continue
            
        # 5. Image (![alt](path))
        image_match = re.match(r'^!\[([^\]]*)\]\((.*?)\)', line_stripped)
        if image_match:
            finalize_markdown_table()
            finalize_paragraph()
            img_path = image_match.group(2).strip()
            
            # Reformat path to standard format with job_id prefix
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
        
        # 6. Caption detection (Hình, Bảng, Figure, Table, etc)
        caption_match = re.match(r'^(Hình|Figure|Bảng|Table|Fig\.|Tbl\.)\s*\d*[:.]*\s*(.*)', line_stripped, re.IGNORECASE)
        if caption_match:
            current_caption.append(line_stripped)
            continue
        
        # 7. Footnote detection (^, *, †, etc)
        footnote_match = re.match(r'^[\^*†‡§¶]+\s*(.*)', line_stripped)
        if footnote_match:
            current_footnote.append(line_stripped)
            continue

        # 8. Regular text -> paragraph
        if not in_markdown_table:
            current_paragraph = (current_paragraph + " " + line_stripped) if current_paragraph else line_stripped
        else:
            finalize_markdown_table()
            current_paragraph = line_stripped
            
    # Finalize remaining
    finalize_markdown_table()
    finalize_paragraph()
    
    return blocks


# =============================================================================
# BUILD DOCUMENT STRUCTURE (Dùng chung cho tất cả engines)
# =============================================================================

def build_document_structure(
    blocks: List[Dict[str, Any]],
    engine: str,
    job_id: str,
    file_name: str = "",
    total_pages: int = 1,
    images_base_path: str = ""
) -> Dict[str, Any]:
    """
    Build document structure theo schema chuẩn MỚI từ list blocks.
    Dùng chung cho DeepSeek, MinerU, Docling.
    
    Note: process_ocr_to_blocks() đã tự động xây dựng full image paths
    với format: ocr-results/{job_id}/images/{page}_{counter}.ext
    
    Output schema:
    {
        "document_id": "uuid",
        "file_name": "document.pdf",
        "total_pages": 10,
        "content": [
            {"type": "heading", "text": "...", "level": 1, "page_idx": 0},
            {"type": "paragraph", "text": "...", "page_idx": 0},
            {"type": "image", "img_path": "ocr-results/uuid/images/0_0.jpg", "caption": [...], "footnote": [...], "page_idx": 0},
            {"type": "table", "table_body": "| A | B |...", "table_caption": [...], "table_footnote": [...], "page_idx": 0}
        ]
    }
    """
    # Images paths already have full prefix from process_ocr_to_blocks(job_id=...)
    # No need to update unless legacy format detected
    
    return {
        "document_id": job_id,
        "file_name": file_name,
        "total_pages": total_pages,
        "content": blocks
    }