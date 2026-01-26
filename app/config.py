# configs/config.py (hoặc app/core/config.py)

import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# ═══════════════════════════════════════════════════════════════════
# MODEL SETTINGS
# ═══════════════════════════════════════════════════════════════════
BASE_SIZE = 1024
IMAGE_SIZE = 640
CROP_MODE = True
MIN_CROPS = 2
MAX_CROPS = 6
MAX_CONCURRENCY = 32
NUM_WORKERS = 64
PRINT_NUM_VIS_TOKENS = False
SKIP_REPEAT = True
#
# Đọc từ biến môi trường
MODEL_PATH = os.getenv('MODEL_PATH', '')

# ═══════════════════════════════════════════════════════════════════
# OCR ENGINE SETTINGS
# ═══════════════════════════════════════════════════════════════════
OCR_ENGINE = os.getenv('OCR_ENGINE', 'deepseek').lower().strip()
# Valid options: 'deepseek', 'mineru', 'docling', 'docling-vllm'

# ═══════════════════════════════════════════════════════════════════
# INPUT/OUTPUT PATHS
# ═══════════════════════════════════════════════════════════════════
# Base directory của project (ocr_services)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

INPUT_PATH = os.getenv('INPUT_PATH', os.path.join(BASE_DIR, 'uploads'))
OUTPUT_PATH = os.getenv('OUTPUT_PATH', os.path.join(BASE_DIR, 'outputs'))
UPLOAD_PATH = os.getenv('UPLOAD_PATH', os.path.join(BASE_DIR, 'uploads'))

# ═══════════════════════════════════════════════════════════════════
# MINIO SETTINGS
# ═══════════════════════════════════════════════════════════════════
# Đọc từ biến môi trường
MINIO_ENDPOINT = os.getenv('MINIO_ENDPOINT', 'localhost:9000')
MINIO_ACCESS_KEY = os.getenv('MINIO_ACCESS_KEY', '')
MINIO_SECRET_KEY = os.getenv('MINIO_SECRET_KEY', '')

# Bucket cho file input (PDF từ upload service)
MINIO_INPUT_BUCKET = os.getenv('MINIO_INPUT_BUCKET', 'document-uploads')

# Bucket cho file output (kết quả OCR)
MINIO_OUTPUT_BUCKET = os.getenv('MINIO_OUTPUT_BUCKET', 'ocr-results')

# Legacy - để tương thích code cũ (alias cho OUTPUT bucket)
MINIO_BUCKET_NAME = MINIO_OUTPUT_BUCKET

# ═══════════════════════════════════════════════════════════════════
# DATABASE & MESSAGE QUEUE
# ═══════════════════════════════════════════════════════════════════
DATABASE_URL = os.getenv('DATABASE_URL', '')

# RabbitMQ - clean up URL
raw_rabbit = os.getenv('RABBIT_URL', '')
RABBIT_URL = (raw_rabbit.strip().rstrip('/') + '/') if raw_rabbit else ''

# RabbitMQ Queue Names
QUEUE_UPLOADS = os.getenv('RABBIT_QUEUE_UPLOADS', 'queue_uploads')   # Queue nhận message upload
QUEUE_FINISHED = os.getenv('RABBIT_QUEUE_FINISHED', 'queue_finished') # Queue gửi kết quả sau xử lý

# Redis (dùng cho Celery result backend)
REDIS_URL = os.getenv('REDIS_URL', '')

# ═══════════════════════════════════════════════════════════════════
# OTHER SETTINGS
# ═══════════════════════════════════════════════════════════════════
MAX_UPLOAD_MB = int(os.getenv('MAX_UPLOAD_MB', '200'))
PROMPT = '<image>\n<|grounding|>Convert the document to markdown.'
_IMAGE_TOKEN = "<image>"
CHUNK_SIZE = 40

# ═══════════════════════════════════════════════════════════════════
# OCR ENGINE SELECTION
# ═══════════════════════════════════════════════════════════════════
# Chọn engine chính: "auto", "deepseek", "mineru", hoặc "docling"
# 
# "auto" (mặc định):
#   - PDF >2MB: MinerU (tốc độ, tóm tắt tốt)
#   - PDF <2MB: Deepseek (chi tiết, fine-grained)
#   - Image: Deepseek (OCR optimized)
#   - Fallback: Docling nếu engine chính bị lỗi
#
# Cố định engine: "deepseek", "mineru", "docling"
#   - Dùng engine cố định cho tất cả files
#   - Fallback: Docling nếu engine chính bị lỗi
#
OCR_ENGINE = os.getenv('OCR_ENGINE', 'auto').lower()
if OCR_ENGINE not in ['auto', 'deepseek', 'mineru', 'docling']:
    raise ValueError(f"Invalid OCR_ENGINE: {OCR_ENGINE}. Must be 'auto', 'deepseek', 'mineru', or 'docling'")

# ═══════════════════════════════════════════════════════════════════
# VLLM SERVER SETTINGS (from MinerU)
# ═══════════════════════════════════════════════════════════════════
VLLM_MODEL_PATH = os.getenv('VLLM_MODEL_PATH', '')
VLLM_PORT = int(os.getenv('VLLM_PORT', '30000'))
VLLM_GPU_MEMORY_FRACTION = float(os.getenv('VLLM_GPU_MEMORY_FRACTION', '0.9'))
VLLM_DTYPE = os.getenv('VLLM_DTYPE', 'float16')  # 'float16', 'float32', 'bfloat16'
VLLM_MAX_MODEL_LEN = int(os.getenv('VLLM_MAX_MODEL_LEN', '4096'))
VLLM_USE_V1 = int(os.getenv('VLLM_USE_V1', '1'))  # 0 or 1
OMP_NUM_THREADS = int(os.getenv('OMP_NUM_THREADS', '1'))

# Custom Logits Processors
VLLM_CUSTOM_LOGITS_PROCESSORS = os.getenv('VLLM_CUSTOM_LOGITS_PROCESSORS', 'false').lower() == 'true'

# ═══════════════════════════════════════════════════════════════════
# TOKENIZER INITIALIZATION
# ═══════════════════════════════════════════════════════════════════
try:
    from transformers import AutoTokenizer
    TOKENIZER = AutoTokenizer.from_pretrained(MODEL_PATH, trust_remote_code=True)
    print(f"✅ Tokenizer loaded from: {MODEL_PATH}")
except Exception as e:
    TOKENIZER = None
    print(f"⚠️ Không load được Tokenizer DeepSeek: {e}. Worker sẽ chạy ở chế độ dự phòng.")