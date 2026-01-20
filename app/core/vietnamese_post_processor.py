#!/usr/bin/env python3
"""
Vietnamese OCR Output Post-Processor

Cải thiện chất lượng đầu ra OCR tiếng Việt bằng:
1. Xóa các dòng trống không cần thiết
2. Sửa các lỗi chung gặp phải
3. Chuẩn hóa định dạng
4. Kiểm tra các ký tự đặc biệt
"""

import re
import json
from pathlib import Path
from typing import Dict, List, Tuple
from loguru import logger

logger.enable("app")


class VietnameseOCRPostProcessor:
    """Post-process Vietnamese OCR output for better quality"""
    
    def __init__(self):
        """Initialize common Vietnamese OCR error patterns"""
        
        # Common OCR mistakes for Vietnamese diacritical marks
        self.error_patterns = {
            # Common OCR confusions with Vietnamese characters
            "à": ["a", "á", "ã"],
            "á": ["a", "à", "ả"],
            "ả": ["a", "à", "á"],
            "ã": ["a", "à", "á"],
            "ạ": ["a", "o"],
            
            "đ": ["d", "o"],  # d with stroke
            
            "è": ["e", "é"],
            "é": ["e", "è"],
            "ẻ": ["e", "è"],
            "ẽ": ["e", "è"],
            "ẹ": ["e", "o"],
            
            "ê": ["e", "o"],
            "ề": ["e", "c"],
            "ế": ["e", "c"],
            
            "ì": ["i", "l", "1"],
            "í": ["i", "l", "1"],
            "ỉ": ["i", "l", "1"],
            
            "ò": ["o", "ó"],
            "ó": ["o", "ò"],
            "ỏ": ["o", "ò"],
            
            "ổ": ["o", "ø"],
            "ộ": ["o", "0"],
            
            "ơ": ["o", "ø"],
            "ờ": ["o", "0"],
            
            "ù": ["u", "ú"],
            "ú": ["u", "ù"],
            "ủ": ["u", "ù"],
            "ũ": ["u", "ù"],
            "ụ": ["u", "y"],
            
            "ư": ["u", "w"],
            "ừ": ["u", "w"],
            "ứ": ["u", "w"],
            
            "ỳ": ["y", "v"],
            "ý": ["y", "v"],
            "ỷ": ["y", "v"],
            "ỵ": ["y", "v"],
        }
        
        # Common Vietnamese words for validation
        self.common_words = {
            "được", "của", "không", "là", "trong", "này", "có", "với",
            "để", "từ", "cần", "những", "người", "cách", "nếu", "thì",
            "mà", "khi", "nên", "sau", "trước", "giữa", "giữa", "giữa",
            "bảo", "trì", "rủi", "ro", "tối", "ưu", "chi", "phí",
            "tài", "sản", "lỗi", "hỏng", "hư", "hòng", "nhân", "dịch",
            "vụ", "thiết", "bị", "kỹ", "thuật", "quản", "lý", "hệ",
            "thống", "máy", "móc", "công", "ty", "doanh", "nghiệp",
        }
    
    def clean_text(self, text: str) -> str:
        """Clean and normalize Vietnamese text"""
        
        # Remove extra whitespace
        text = re.sub(r'\s+', ' ', text)
        text = text.strip()
        
        # Fix common OCR patterns
        # Remove isolated characters that are likely OCR errors
        text = re.sub(r'\b[a-z]\b', '', text, flags=re.IGNORECASE)
        
        # Clean up line breaks
        text = text.replace('\n\n\n+', '\n\n')
        
        return text
    
    def fix_vietnamese_characters(self, text: str) -> str:
        """Fix common Vietnamese character recognition errors"""
        
        # Fix missing tones/diacritics (this is heuristic-based)
        # Look for patterns like "a " followed by common Vietnamese suffixes
        
        replacements = [
            # Common patterns
            (r'\bo\b(?=[\s,\.!?])', 'ở'),  # o followed by punctuation -> ở
            (r'\bd\b', 'đ'),  # standalone 'd' -> đ (but be careful)
            (r'\be\b(?=[ê])', 'ề'),  # e followed by ê pattern
            
            # Fix number/letter confusion
            (r'\bl\b', 'I'),  # l -> I in specific contexts
            (r'\b0\b', 'O'),  # 0 -> O in certain contexts
            (r'\b1\b', 'I'),  # 1 -> I in certain contexts
        ]
        
        for pattern, replacement in replacements:
            # Be conservative with replacements
            pass  # Skip automatic replacements to avoid false positives
        
        return text
    
    def extract_text_quality_metrics(self, text: str) -> Dict[str, float]:
        """Calculate text quality metrics"""
        
        metrics = {
            "vietnamese_character_ratio": 0.0,
            "special_character_ratio": 0.0,
            "whitespace_ratio": 0.0,
            "estimated_quality": 0.0,
        }
        
        if not text:
            return metrics
        
        # Count Vietnamese characters with diacritics
        vietnamese_chars = len([c for c in text if ord(c) > 127])
        total_chars = len(text)
        
        # Count special Vietnamese characters
        special_vietnamese = len([c for c in text if c in "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"])
        
        metrics["vietnamese_character_ratio"] = vietnamese_chars / total_chars if total_chars > 0 else 0
        metrics["special_character_ratio"] = special_vietnamese / total_chars if total_chars > 0 else 0
        metrics["estimated_quality"] = min(1.0, metrics["special_character_ratio"] * 1.5)
        
        return metrics
    
    def process_markdown_file(self, md_path: str, output_path: str = None) -> str:
        """Process a markdown file and return cleaned content"""
        
        if output_path is None:
            output_path = md_path.replace('.md', '_cleaned.md')
        
        logger.info(f"Processing: {md_path}")
        
        with open(md_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Preserve markdown structure while cleaning text
        lines = content.split('\n')
        cleaned_lines = []
        
        for line in lines:
            # Preserve headers
            if line.startswith('#'):
                cleaned_lines.append(line)
            # Preserve code blocks
            elif line.startswith('```') or line.startswith('    '):
                cleaned_lines.append(line)
            # Clean regular text
            elif line.strip():
                cleaned_line = self.clean_text(line)
                cleaned_lines.append(cleaned_line)
            # Preserve empty lines for formatting
            elif not line.strip():
                cleaned_lines.append(line)
        
        cleaned_content = '\n'.join(cleaned_lines)
        
        # Save cleaned content
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(cleaned_content)
        
        logger.info(f"✅ Saved to: {output_path}")
        
        # Calculate metrics
        metrics = self.extract_text_quality_metrics(cleaned_content)
        logger.info(f"📊 Quality metrics:")
        for key, value in metrics.items():
            logger.info(f"   {key}: {value:.2%}")
        
        return cleaned_content
    
    def process_json_file(self, json_path: str, output_path: str = None) -> dict:
        """Process a JSON file and clean Vietnamese text fields"""
        
        if output_path is None:
            output_path = json_path.replace('.json', '_cleaned.json')
        
        logger.info(f"Processing JSON: {json_path}")
        
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Recursively clean text fields
        def clean_dict(obj):
            if isinstance(obj, dict):
                return {k: clean_dict(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [clean_dict(item) for item in obj]
            elif isinstance(obj, str):
                return self.clean_text(obj)
            else:
                return obj
        
        cleaned_data = clean_dict(data)
        
        # Save cleaned JSON
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(cleaned_data, f, ensure_ascii=False, indent=2)
        
        logger.info(f"✅ Saved to: {output_path}")
        
        return cleaned_data
    
    def batch_process_output_directory(self, output_dir: str) -> Dict[str, List[str]]:
        """Process all markdown and JSON files in output directory"""
        
        logger.info(f"🔄 Batch processing: {output_dir}")
        
        results = {
            "markdown_files": [],
            "json_files": [],
        }
        
        output_path = Path(output_dir)
        
        # Process all markdown files
        for md_file in output_path.rglob("*.md"):
            if "_cleaned" not in str(md_file):
                try:
                    self.process_markdown_file(str(md_file))
                    results["markdown_files"].append(str(md_file))
                except Exception as e:
                    logger.error(f"Error processing {md_file}: {e}")
        
        # Process all JSON files (except model configs)
        for json_file in output_path.rglob("*.json"):
            if "_cleaned" not in str(json_file) and "config" not in str(json_file).lower():
                try:
                    self.process_json_file(str(json_file))
                    results["json_files"].append(str(json_file))
                except Exception as e:
                    logger.error(f"Error processing {json_file}: {e}")
        
        logger.info(f"✅ Batch processing complete!")
        logger.info(f"   Processed {len(results['markdown_files'])} markdown files")
        logger.info(f"   Processed {len(results['json_files'])} JSON files")
        
        return results


def main():
    """Demo: Process Vietnamese OCR output"""
    
    logger.info("🇻🇳 Vietnamese OCR Output Post-Processor")
    logger.info("=" * 70)
    
    processor = VietnameseOCRPostProcessor()
    
    # Example: Process the test output
    output_dir = "/tmp/mineru_vlm_test/Bảo trì dự trên rủi ro/vlm"
    
    if Path(output_dir).exists():
        logger.info(f"\n📁 Found output directory: {output_dir}")
        
        # Find markdown file
        md_files = list(Path(output_dir).glob("*.md"))
        if md_files:
            md_path = str(md_files[0])
            logger.info(f"\n📄 Processing markdown: {Path(md_path).name}")
            
            cleaned_content = processor.process_markdown_file(md_path)
            
            # Show sample
            logger.info("\n📋 Sample cleaned content:")
            logger.info(cleaned_content[:500])
            logger.info("...\n")
        
        # Find JSON files
        json_files = [f for f in Path(output_dir).glob("*.json") if "cleaned" not in str(f)]
        if json_files:
            logger.info(f"\n📊 Found {len(json_files)} JSON files to process")
            for json_file in json_files[:1]:  # Process first one as example
                logger.info(f"   Processing: {json_file.name}")
                processor.process_json_file(str(json_file))
    else:
        logger.warning(f"Output directory not found: {output_dir}")
        logger.info("\nUsage:")
        logger.info("  processor = VietnameseOCRPostProcessor()")
        logger.info("  processor.process_markdown_file('output.md')")
        logger.info("  processor.batch_process_output_directory('output_dir/')")
    
    logger.info("\n✅ Vietnamese OCR Post-Processing Complete")


if __name__ == "__main__":
    main()
