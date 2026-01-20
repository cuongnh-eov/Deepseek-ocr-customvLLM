#!/usr/bin/env python3
"""
MinerU OCR Worker - Alternative using PaddleOCR + Layout Analysis
Instead of full MinerU with YOLO, use simpler approach with PaddleOCR
"""

import sys
import json
import os
import shutil
from pathlib import Path
from datetime import datetime, timezone

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.utils.postprocess_json import process_ocr_to_blocks


def main(config_path: str):
    """
    Main worker function cho MinerU engine (using PaddleOCR fallback)
    
    Args:
        config_path: Đường dẫn tới file config JSON
    """
    # Load config
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    input_path = config['input_path']
    output_dir = config['output_dir']
    job_id = config['job_id']
    
    print(f"🚀 [MinerU Worker - PaddleOCR Mode] Starting...")
    print(f"   Input: {input_path}")
    print(f"   Output: {output_dir}")
    print(f"   Job ID: {job_id}")
    
    try:
        import torch
        import cv2
        import numpy as np
        from pdf2image import convert_from_path
        
        # Check GPU
        if torch.cuda.is_available():
            print(f"✅ GPU: {torch.cuda.get_device_name(0)}")
            device = "cuda"
        else:
            print("⚠️  GPU not available, using CPU")
            device = "cpu"
        
        # Prepare paths
        input_path = Path(input_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        
        original_filename = input_path.name
        file_stem = input_path.stem
        
        print(f"📄 Processing: {original_filename}")
        
        # Convert PDF to images
        print("🖼️  Converting PDF to images...")
        images = convert_from_path(str(input_path), first_page=None, last_page=None)
        print(f"✅ {len(images)} pages converted")
        
        # Initialize PaddleOCR
        print("🔍 Initializing PaddleOCR...")
        from paddleocr import PaddleOCR
        
        ocr = PaddleOCR(use_gpu=(device == "cuda"), lang="ch")
        
        # Process all pages
        all_blocks = []
        full_raw_md = []
        
        for page_idx, image in enumerate(images, 1):
            print(f"📄 Page {page_idx}/{len(images)}: Processing...")
            
            # Convert PIL image to numpy array
            image_np = np.array(image)
            
            # Run OCR on page
            result = ocr.ocr(image_np, cls=True)
            
            # Extract text from result
            page_text = ""
            if result:
                for line in result:
                    if line:
                        for word_info in line:
                            text = word_info[1][0]  # Get text
                            conf = word_info[1][1]  # Get confidence
                            if conf > 0.3:  # Filter low confidence
                                page_text += text + " "
            
            if page_text.strip():
                full_raw_md.append(f"## Page {page_idx}\n\n{page_text.strip()}\n\n")
                
                # Add to blocks
                blocks = process_ocr_to_blocks(page_text, page_idx=page_idx - 1)
                all_blocks.extend(blocks)
            
            # Save page image
            page_image_path = images_dir / f"page_{page_idx}.jpg"
            image.save(str(page_image_path))
            print(f"   ✅ Saved image: page_{page_idx}.jpg")
        
        # Save outputs
        print("💾 Saving outputs...")
        
        # Raw markdown
        raw_md_path = output_dir / f"{job_id}_raw.md"
        with open(raw_md_path, 'w', encoding='utf-8') as f:
            f.write("# OCR Output (Raw)\n\n")
            f.write("".join(full_raw_md))
        print(f"✅ Raw markdown saved: {job_id}_raw.md")
        
        # Clean markdown (same as raw for now)
        clean_md_path = output_dir / f"{job_id}.md"
        with open(clean_md_path, 'w', encoding='utf-8') as f:
            f.write("# OCR Output (Cleaned)\n\n")
            f.write("".join(full_raw_md))
        print(f"✅ Clean markdown saved: {job_id}.md")
        
        # Blocks JSON
        blocks_path = output_dir / "blocks.json"
        with open(blocks_path, 'w', encoding='utf-8') as f:
            json.dump(all_blocks, f, ensure_ascii=False, indent=2)
        print(f"✅ Blocks JSON saved: blocks.json ({len(all_blocks)} blocks)")
        
        # Result JSON
        result_json = {
            "job_id": job_id,
            "status": "completed",
            "model": "mineru",
            "total_pages": len(images),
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
        print(f"✅ Result JSON saved: {job_id}_result.json")
        
        print(f"✅ Processing complete!")
        return json.dumps(result_json)
        
    except Exception as e:
        print(f"❌ Error: {e}")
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
