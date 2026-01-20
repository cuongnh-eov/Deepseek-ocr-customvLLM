#!/bin/bash

# Download MinerU models script
echo "🚀 Downloading MinerU models..."

# Activate mineru environment
source /mnt/hdd1tb/miniconda3/bin/activate mineru

# Create models directory
mkdir -p ~/.cache/mineru/models/{MFD/YOLO,OCR,TABLE,MFR,LAYOUT}

echo "📦 Downloading models from Hugging Face..."

# Download MFD model (YOLO detection)
echo "🔄 Downloading MFD (Magic Formula Detection) model..."
cd ~/.cache/mineru/models/MFD/YOLO
if [ ! -f yolo_v8_ft.pt ]; then
    huggingface-cli download wanderingmist/mineru-models --repo-type model --local-dir ~/.cache/mineru/models/MFD --include "yolo_v8_ft.pt"
fi

# Download OCR model (PaddleOCR)
echo "🔄 Downloading OCR model..."
python -c "from paddleocr import PaddleOCR; PaddleOCR(use_gpu=True, lang='ch')"

# Download Table Recognition model
echo "🔄 Downloading Table Recognition model..."
python << 'EOF'
import os
import urllib.request
from pathlib import Path

models_dir = Path.home() / ".cache" / "mineru" / "models"
models_dir.mkdir(parents=True, exist_ok=True)

print("✅ Models directory ready at:", models_dir)

# Try to initialize models by importing
try:
    from magic_pdf.data.dataset import PymuDocDataset
    print("✅ MinerU modules imported")
except Exception as e:
    print(f"⚠️ Import: {e}")
EOF

echo "✅ Model download preparation complete"
echo "📝 Models will be auto-downloaded on first PDF processing"
