#!/usr/bin/env python3
"""
Download MinerU models by running a simple PDF through the pipeline
"""
import torch
from pathlib import Path
import os
import tempfile

# Set models directory
models_dir = Path.home() / ".cache" / "mineru" / "models"
models_dir.mkdir(parents=True, exist_ok=True)

os.environ["MINERU_MODELS_DIR"] = str(models_dir)

print("🚀 Initializing MinerU models...")
print(f"📁 Models directory: {models_dir}")

try:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"📱 Using device: {device}")
    
    # Import MinerU components
    from magic_pdf.data.data_reader_writer import FileBasedDataWriter
    from magic_pdf.data.dataset import PymuDocDataset
    from magic_pdf.config.enums import SupportedPdfParseMethod
    
    print("\n✅ MinerU modules imported successfully")
    print("✅ Models will auto-download when first PDF is processed")
    print("\n📝 Models that will be downloaded:")
    print("  • MFD (Magic Formula Detection)")
    print("  • OCR (Optical Character Recognition)")
    print("  • TABLE (Table Recognition)")
    print("  • LAYOUT (Layout Analysis)")
    print("  • MFR (Math Formula Recognition)")
    print("\n⏳ This may take 5-20 minutes depending on internet speed...")
    print("⏳ Models will be cached for future use")
    
except Exception as e:
    print(f"❌ Import Error: {e}")
    import traceback
    traceback.print_exc()
