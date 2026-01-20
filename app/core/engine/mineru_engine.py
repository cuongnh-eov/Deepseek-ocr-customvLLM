import json
import logging
import subprocess
from pathlib import Path
from typing import List, Dict, Any, Optional, Union
from datetime import datetime

from app.core.engine.base import BaseOCRParser
from app.utils.format_output import format_output_with_metadata, save_output_json

_log = logging.getLogger(__name__)


class MineruExecutionError(Exception):
    """Catch mineru error"""

    def __init__(self, return_code, error_msg):
        self.return_code = return_code
        self.error_msg = error_msg
        super().__init__(
            f"Mineru command failed with return code {return_code}: {error_msg}"
        )


class MineruEngine(BaseOCRParser):
    """
    MinerU 2.0 OCR Parser - Subprocess-based CLI
    Converts Mineru output format to standardized OCR format (compatible with Deepseek)
    
    Mineru generates: {filename}_content_list.json with blocks
    We convert to: {filename}.json with standardized format (metadata + content)
    """

    def check_installation(self) -> bool:
        """Check if magic-pdf CLI is installed"""
        try:
            subprocess.run(["magic-pdf", "--version"], capture_output=True, check=True)
            return True
        except:
            return False

    def _run_mineru_command(
        self,
        input_path: str,
        output_dir: str,
        method: str = "auto",
        lang: Optional[str] = None,
        backend: Optional[str] = None,
        device: Optional[str] = None,
    ) -> None:
        """
        Run mineru command line tool
        
        Args:
            input_path: Path to input PDF/image file
            output_dir: Output directory path
            method: Parsing method (auto, txt, ocr)
            lang: Document language for OCR optimization
            backend: Parsing backend
            device: Inference device (cpu, cuda, etc.)
        """
        cmd = [
            "magic-pdf",
            "-p", str(input_path),
            "-o", str(output_dir),
            "-m", method,
        ]

        if backend:
            cmd.extend(["-b", backend])
        if lang:
            cmd.extend(["-l", lang])
        if device:
            cmd.extend(["-d", device])

        _log.info(f"🔄 Executing mineru command: {' '.join(cmd)}")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding='utf-8',  # Handle Vietnamese/Unicode characters
                errors='replace',   # Replace undecodable bytes instead of failing
                check=False,  # Don't raise on non-zero exit
                timeout=600  # 10 minutes timeout
            )

            if result.returncode != 0:
                error_msg = result.stderr or result.stdout
                _log.error(f"Mineru error: {error_msg}")
                raise MineruExecutionError(result.returncode, error_msg)

            _log.info("[MinerU] ✅ Command executed successfully")

        except subprocess.TimeoutExpired:
            raise RuntimeError("Mineru command timeout (10 minutes exceeded)")
        except FileNotFoundError:
            raise RuntimeError(
                "magic-pdf command not found. Install with: pip install -U 'mineru[full]'"
            )
        except MineruExecutionError:
            raise
        except Exception as e:
            _log.error(f"Unexpected error running mineru: {e}")
            raise RuntimeError(f"Mineru execution failed: {e}") from e

    def _read_mineru_output(
        self,
        output_dir: Path,
        file_stem: str,
        method: str = "auto"
    ) -> List[Dict[str, Any]]:
        """
        Read Mineru output files and convert to standardized format
        
        Mineru 2.7.1+ generates in output_dir (which is {parent}/{file_stem}):
        - {method_name}/ subdirectory (e.g., hybrid_auto/)
          - {file_stem}_content_list_v2.json
          - {file_stem}_content_list.json
          - {file_stem}.md
          - images/ directory
        
        Returns standardized blocks list
        """
        # Check different possible paths where mineru outputs files
        json_file = None
        images_dir = None

        # Try v2 format first (MinerU 2.7.1+): output_dir/{method_name}/
        # Method name is typically "hybrid_auto", "hybrid_ocr", etc.
        # output_dir is already {parent}/{file_stem}, so search directly
        if not json_file:
            search_paths = list(Path(output_dir).glob("*/"))
            for method_dir in search_paths:
                # Try v2 format
                v2_json = method_dir / f"{file_stem}_content_list_v2.json"
                if v2_json.exists():
                    json_file = v2_json
                    images_dir = method_dir / "images"
                    break
                # Try regular format
                content_json = method_dir / f"{file_stem}_content_list.json"
                if content_json.exists():
                    json_file = content_json
                    images_dir = method_dir / "images"
                    break

        # Try direct output (for edge cases)
        if not json_file:
            direct_json = output_dir / f"{file_stem}_content_list.json"
            if direct_json.exists():
                json_file = direct_json
                images_dir = output_dir / "images"

        # Try recursive search as fallback
        if not json_file:
            results = list(Path(output_dir).rglob(f"{file_stem}_content_list*.json"))
            if results:
                json_file = results[0]
                images_dir = json_file.parent / "images"

        if not json_file or not json_file.exists():
            _log.warning(f"Mineru JSON file not found in {output_dir}")
            return []

        # Read JSON content list from Mineru
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            _log.error(f"Failed to read Mineru JSON: {e}")
            return []

        # MinerU 2.7.1 returns data as list[list[blocks]] (by page)
        # or as dict with pages key. Flatten to single list
        mineru_blocks = []
        if isinstance(data, list):
            if data and isinstance(data[0], list):
                # List of pages
                for page_idx, page_blocks in enumerate(data):
                    for block in page_blocks:
                        block["page_idx"] = page_idx
                        mineru_blocks.append(block)
            else:
                # Flat list
                mineru_blocks = data
        elif isinstance(data, dict) and "pages" in data:
            # Dict with pages key
            for page_idx, page_blocks in enumerate(data["pages"]):
                for block in page_blocks:
                    block["page_idx"] = page_idx
                    mineru_blocks.append(block)
        else:
            mineru_blocks = data if isinstance(data, list) else [data]

        # Convert Mineru format to standardized format
        standardized_blocks = self._convert_mineru_blocks(mineru_blocks, images_dir, json_file)
        return standardized_blocks

    def _convert_mineru_blocks(
        self,
        mineru_blocks: List[Dict[str, Any]],
        images_dir: Optional[Path] = None,
        json_file: Optional[Path] = None
    ) -> List[Dict[str, Any]]:
        """
        Convert Mineru 2.7.1 block format to standardized format
        
        MinerU 2.7.1 blocks contain: type, bbox, content (with nested structure)
        - paragraph: content.paragraph_content[].content
        - title: content.title_content[].content
        - page_header/page_footer: content with text
        - image: content or img_path
        - table: content as markdown
        
        We convert to: type, text/img_path, page_idx, image_caption
        """
        standardized = []

        for block in mineru_blocks:
            if not isinstance(block, dict):
                continue

            block_type = block.get("type", "").lower()
            page_idx = block.get("page_idx", 0)  # Use page_idx from block if available
            
            try:
                if block_type in ["paragraph", "text"]:
                    content = block.get("content", {})
                    text_parts = []
                    
                    # Extract text from paragraph_content
                    if "paragraph_content" in content:
                        for item in content["paragraph_content"]:
                            if isinstance(item, dict) and item.get("type") == "text":
                                text_parts.append(item.get("content", ""))
                    
                    # Extract from direct text field
                    elif "text" in content:
                        text_parts.append(content["text"])
                    
                    # Legacy format
                    elif isinstance(content, str):
                        text_parts.append(content)
                    
                    text = " ".join(text_parts).strip()
                    if text:
                        standardized.append({
                            "type": "text",
                            "text": text,
                            "page_idx": page_idx
                        })

                elif block_type in ["title", "heading"]:
                    content = block.get("content", {})
                    text_parts = []
                    
                    # Extract from title_content
                    if "title_content" in content:
                        for item in content["title_content"]:
                            if isinstance(item, dict) and item.get("type") == "text":
                                text_parts.append(item.get("content", ""))
                    
                    # Legacy
                    elif isinstance(content, str):
                        text_parts.append(content)
                    
                    text = " ".join(text_parts).strip()
                    if text:
                        standardized.append({
                            "type": "text",
                            "text": text,
                            "page_idx": page_idx
                        })

                elif block_type in ["page_header", "page_footer", "header", "footer"]:
                    content = block.get("content", {})
                    text_parts = []
                    
                    # Extract from page_header_content/page_footer_content
                    for key in ["page_header_content", "page_footer_content", "header_content", "footer_content"]:
                        if key in content:
                            for item in content[key]:
                                if isinstance(item, dict) and item.get("type") == "text":
                                    text_parts.append(item.get("content", ""))
                    
                    text = " ".join(text_parts).strip()
                    if text:
                        standardized.append({
                            "type": "text",
                            "text": text,
                            "page_idx": page_idx
                        })

                elif block_type == "image":
                    img_path = block.get("img_path", "")
                    if not img_path and images_dir:
                        # Try to find image from bbox or block data
                        bbox = block.get("bbox", [])
                        img_path = str(images_dir)
                    
                    if img_path:
                        standardized.append({
                            "type": "image",
                            "img_path": img_path,
                            "image_caption": [],
                            "page_idx": page_idx
                        })

                elif block_type == "table":
                    content = block.get("content", {})
                    html_table = ""
                    
                    if isinstance(content, dict):
                        # Get HTML table from MinerU
                        html_table = content.get("html", "")
                    elif isinstance(content, str):
                        html_table = content
                    
                    if html_table:
                        # Parse HTML table to rows
                        import re as regex_module
                        row_matches = regex_module.findall(r'<tr.*?>(.*?)</tr>', html_table, regex_module.IGNORECASE | regex_module.DOTALL)
                        
                        table_rows = []
                        for row_content in row_matches:
                            cell_matches = regex_module.findall(r'<td.*?>(.*?)</td>', row_content, regex_module.IGNORECASE | regex_module.DOTALL)
                            cleaned_cells = [cell.strip() for cell in cell_matches]
                            if cleaned_cells:
                                table_rows.append(cleaned_cells)
                        
                        if table_rows:
                            # Validate and convert to markdown format
                            from app.utils.utils import validate_financial_rows
                            val_result = validate_financial_rows(table_rows)
                            
                            # Build markdown table with header, separator, data rows
                            markdown_lines = []
                            if len(table_rows) > 0:
                                # Header row
                                markdown_lines.append('|' + '|'.join(table_rows[0]) + '|')
                                # Separator row
                                separator = '|' + '|'.join(['---'] * len(table_rows[0])) + '|'
                                markdown_lines.append(separator)
                                # Data rows
                                for row in table_rows[1:]:
                                    markdown_lines.append('|' + '|'.join(row) + '|')
                            
                            table_body = '\n'.join(markdown_lines)
                            standardized.append({
                                "type": "table",
                                "table_body": table_body,
                                "table_caption": [],
                                "validation": val_result,
                                "page_idx": page_idx
                            })

                elif block_type == "equation":
                    content = block.get("content", {})
                    text = content if isinstance(content, str) else str(content)
                    
                    if text:
                        standardized.append({
                            "type": "equation",
                            "text": text,
                            "page_idx": page_idx
                        })

            except Exception as e:
                _log.warning(f"Error converting block type {block_type}: {e}")
                continue

        return standardized

    def parse(self, input_path: str, output_dir: str) -> List[Dict[str, Any]]:
        """
        Parse PDF/image using MinerU 2.7.1+
        
        Args:
            input_path: Path to PDF or image file
            output_dir: Output directory (like /outputs/{job_id})
            
        Returns:
            List of standardized blocks compatible with Deepseek format
        """
        input_path = Path(input_path)
        file_stem = input_path.stem

        if not input_path.exists():
            raise FileNotFoundError(f"Input file not found: {input_path}")

        # MinerU outputs to: output_dir/{file_stem}/{method_name}/
        # where method_name is auto, hybrid_auto, hybrid_ocr, etc.
        # We pass output_dir directly, MinerU will create {file_stem}/ automatically
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Extract job_id from output_dir path
        try:
            job_id = output_dir.name if output_dir.name else "mineru"
        except:
            job_id = "mineru"

        _log.info(f"🔄 Parsing with MinerU: {input_path}")

        try:
            # Determine file type and method
            file_ext = input_path.suffix.lower()
            if file_ext in [".pdf"]:
                method = "auto"  # Auto-detect between txt and ocr
            elif file_ext in [".png", ".jpg", ".jpeg", ".bmp", ".tiff"]:
                method = "ocr"
            else:
                method = "auto"

            # Run mineru command - pass output_dir directly
            # MinerU will create {file_stem}/ inside it automatically
            self._run_mineru_command(
                input_path=str(input_path),
                output_dir=str(output_dir),
                method=method,
            )

            # Read and convert mineru output
            # MinerU creates: output_dir/{file_stem}/{method_name}/
            work_dir = output_dir / file_stem
            work_dir.mkdir(parents=True, exist_ok=True)  # Ensure work_dir exists
            
            blocks = self._read_mineru_output(work_dir, file_stem, method=method)
            blocks = [b for b in blocks if b is not None]

            # Format with metadata (standardized format)
            total_pages = len(set(b.get("page_idx", 0) for b in blocks)) if blocks else 0
            output_data = format_output_with_metadata(
                blocks,
                input_path.name,
                total_pages
            )

            # Save blocks as JSON (standardized format with metadata)
            blocks_file = work_dir / "blocks.json"
            save_output_json(output_data, blocks_file)

            _log.info(f"✅ MinerU extracted {len(blocks)} blocks")
            _log.info(f"💾 Saved to {blocks_file}")
            return blocks

        except MineruExecutionError as e:
            _log.error(f"MinerU execution error: {e}")
            raise RuntimeError(f"MinerU parsing failed: {e}")
        except Exception as e:
            _log.error(f"Error: {e}")
            raise
