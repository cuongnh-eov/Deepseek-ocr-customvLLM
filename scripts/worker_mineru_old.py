#!/usr/bin/env python3
"""
MinerU OCR Worker - Chạy trong conda env: mineru
Xử lý OCR bằng MinerU CLI
"""

import sys
import json
import os
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


def main(config_path: str):
    """
    Main worker function cho MinerU engine
    
    Args:
        config_path: Đường dẫn tới file config JSON
    """
    # Load config
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    input_path = config['input_path']
    output_dir = config['output_dir']
    job_id = config['job_id']
    
    print(f"🚀 [MinerU Worker] Starting...")
    print(f"   Input: {input_path}")
    print(f"   Output: {output_dir}")
    print(f"   Job ID: {job_id}")
    
    try:
        # Import MinerU engine
        from app.core.engine.mineru_engine import MineruEngine
        
        # Create engine instance
        engine = MineruEngine()
        
        # Check installation
        if not engine.check_installation():
            raise RuntimeError("MinerU CLI not installed in this conda environment")
        
        print("✅ MinerU CLI found")
        
        # Execute parsing
        print("📦 Executing MinerU parsing...")
        blocks = engine.parse(input_path, output_dir)
        
        print(f"✅ MinerU parsing completed. Blocks: {len(blocks)}")
        
        # ========== SAVE OUTPUT FILES ==========
        import os
        from datetime import datetime, timezone
        from pathlib import Path
        
        # Get original filename
        original_filename = Path(input_path).name
        
        # Get total pages (MinerU blocks have page_idx)
        total_pages = len(set(b.get("page_idx", 0) for b in blocks)) if blocks else 1
        
        # 1. Save Blocks JSON with metadata
        blocks_data = {
            "metadata": {
                "source_filename": original_filename,
                "total_pages": total_pages,
                "processed_at": datetime.now(timezone.utc).isoformat(),
                "engine": "mineru"
            },
            "content": blocks
        }
        blocks_path = os.path.join(output_dir, "blocks.json")
        with open(blocks_path, "w", encoding="utf-8") as f:
            json.dump(blocks_data, f, ensure_ascii=False, indent=2)
        print(f"💾 Saved blocks: {blocks_path}")
        
        # 2. Save result summary
        output_json = Path(output_dir) / f"{job_id}_result.json"
        result = {
            "status": "success",
            "engine": "mineru",
            "total_pages": total_pages,
            "blocks_count": len(blocks),
            "files": {
                "blocks": "blocks.json",
                "images": "images/"
            }
        }
        
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        print(f"✅ [MinerU Worker] Completed! Blocks: {len(blocks)}")
        print(f"   Output files:")
        print(f"   - {blocks_path}")
        print(f"   - {output_json}")
        print(f"   - {output_dir}/images/")
        
        return 0
        
    except Exception as e:
        print(f"❌ [MinerU Worker] Error: {e}")
        import traceback
        traceback.print_exc()
        
        # Save error result
        output_json = Path(output_dir) / f"{job_id}_result.json"
        result = {
            "status": "failed",
            "engine": "mineru",
            "error": str(e)
        }
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        return 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python worker_mineru.py <config_json_path>")
        sys.exit(1)
    
    config_path = sys.argv[1]
    exit_code = main(config_path)
    sys.exit(exit_code)
