# 🚀 OCR Services - Hệ thống OCR phân tán

Hệ thống OCR xử lý tài liệu tiếng Việt với kiến trúc phân tán, hỗ trợ 3 OCR engines (DeepSeek, MinerU, Docling) chạy trong các conda environments riêng biệt.

---

## 📋 Mục lục

- [Tổng quan kiến trúc](#-tổng-quan-kiến-trúc)
- [Luồng xử lý](#-luồng-xử-lý)
- [Cấu trúc thư mục](#-cấu-trúc-thư-mục)
- [Chi tiết từng file](#-chi-tiết-từng-file)
- [Cài đặt & Chạy](#-cài-đặt--chạy)
- [API Endpoints](#-api-endpoints)
- [Cấu hình](#-cấu-hình)

---

## 🏗 Tổng quan kiến trúc

```.
┌─────────────────────────────────────────────────────────────────────────────┐
│                         KIẾN TRÚC HỆ THỐNG OCR                              │
└─────────────────────────────────────────────────────────────────────────────┘

    External Service                                                          
         │                                                                    
         │ 1. Upload PDF lên MinIO (document-uploads bucket)                  
         │ 2. Gửi message vào RabbitMQ (queue_uploads)                        
         ▼                                                                    
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐          
│  FastAPI        │     │ Queue Consumer  │     │ Celery Worker   │          
│  (port 8001)    │     │ (RabbitMQ)      │     │ (OCR Tasks)     │          
│                 │     │                 │     │                 │          
│  start_api.sh   │     │start_consumer.sh│     │start_worker.sh  │          
└────────┬────────┘     └────────┬────────┘     └────────┬────────┘          
         │                       │                       │                    
         │  API để check         │  Lắng nghe            │  Xử lý OCR        
         │  status/results       │  queue_uploads        │  trong conda env   
         │                       │                       │                    
         │                       ▼                       ▼                    
         │              ┌────────────────────────────────────────┐           
         │              │          CELERY TASKS                  │           
         │              │                                        │           
         │              │  1. consume_minio_document_message     │           
         │              │     → Tạo job trong DB                 │           
         │              │                                        │           
         │              │  2. process_ocr_from_minio             │           
         │              │     → Download PDF từ MinIO            │           
         │              │     → Gọi OCR engine                   │           
         │              │     → Upload kết quả lên MinIO         │           
         │              │     → Gửi notification                 │           
         │              └─────────────┬──────────────────────────┘           
         │                            │                                       
         │              ┌─────────────┼─────────────┐                         
         │              ▼             ▼             ▼                         
         │         deepseek.py   docling.py    mineru.py                      
         │         (Vllm env)    (vllm_doc)   (mineru env)                    
         │              │             │             │                         
         │              └─────────────┴─────────────┘                         
         │                            │                                       
         │                            ▼                                       
         │              ┌────────────────────────────┐                        
         │              │ Upload results → MinIO     │                        
         │              │ (ocr-results bucket)       │                        
         │              │                            │                        
         │              │ Gửi message → queue_finished│                       
         ▼              └────────────────────────────┘                        
┌─────────────────────────────────────────────────────────────────┐          
│                      INFRASTRUCTURE                              │          
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │          
│  │ RabbitMQ │  │  Redis   │  │PostgreSQL│  │  MinIO   │        │          
│  │ :5672    │  │  :6379   │  │  :5432   │  │  :9000   │        │          
│  │          │  │          │  │          │  │          │        │          
│  │queue_    │  │ Celery   │  │ OCRJob   │  │document- │        │          
│  │uploads   │  │ backend  │  │ table    │  │uploads   │        │          
│  │queue_    │  │          │  │          │  │ocr-      │        │          
│  │finished  │  │          │  │          │  │results   │        │          
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘        │          
└─────────────────────────────────────────────────────────────────┘          
```

---

## 🔄 Luồng xử lý

```
1️⃣  External Service upload PDF → MinIO (document-uploads bucket)
                 ↓
2️⃣  External Service gửi message → RabbitMQ (queue_uploads)
    Message format:
    {
      "document_id": "uuid",
      "filename": "document.pdf",
      "minio_object_name": "uuid/document.pdf"
    }
                 ↓
3️⃣  queue_consumer.py nhận message
                 ↓
4️⃣  Dispatch Celery task: consume_minio_document_message_task
                 ↓
5️⃣  Tạo OCRJob trong PostgreSQL (status=PENDING)
                 ↓
6️⃣  Dispatch task: process_ocr_from_minio_task
                 ↓
7️⃣  Download PDF từ MinIO → /tmp/
                 ↓
8️⃣  Update DB: status=RUNNING
                 ↓
9️⃣  Gọi process_job_with_multi_env() → chạy worker trong conda env
                 ↓
🔟  Worker (deepseek/docling/mineru) xử lý OCR
    Output: {job_id}.md, {job_id}.json, images/
                 ↓
1️⃣1️⃣ Upload results → MinIO (ocr-results bucket)
    Cấu trúc:
    ocr-results/{job_id}/
    ├── {job_id}.md
    ├── {job_id}.json
    └── images/
        ├── 0_0.jpg
        └── ...
                 ↓
1️⃣2️⃣ Update DB: status=SUCCESS + result URLs
                 ↓
1️⃣3️⃣ Gửi notification → RabbitMQ (queue_finished)
    {
      "job_id": "uuid",
      "status": "success",
      "result_urls": {
        "markdown_url": "minio://ocr-results/...",
        "json_url": "minio://ocr-results/..."
      }
    }
                 ↓
1️⃣4️⃣ Cleanup temp files
```

---

## 📁 Cấu trúc thư mục

```
ocr_services/
├── 📄 README.md                    # File này
├── 📄 .env                         # Cấu hình môi trường (không commit)
├── 📄 .env.example                 # Template cấu hình
├── 📄 requirements.txt             # Python dependencies
├── 📄 docker-compose.infra.yml     # Docker cho infrastructure
├── 📄 docker-compose.services.yml  # Docker cho services
├── 📄 dockerfile                   # Dockerfile cho OCR service
│
├── 🚀 start_api.sh                 # Khởi động FastAPI server
├── 🚀 start_worker.sh              # Khởi động Celery worker
├── 🚀 start_consumer.sh            # Khởi động RabbitMQ consumer
│
├── 📂 app/                         # Core application
│   ├── __init__.py
│   ├── main.py                     # FastAPI entry point
│   ├── config.py                   # Cấu hình từ .env
│   │
│   ├── 📂 api/routes/              # API endpoints
│   │   └── ocr.py                  # OCR API routes
│   │
│   ├── 📂 core/                    # Core components
│   │   ├── celery_app.py           # Celery configuration
│   │   ├── database.py             # SQLAlchemy database
│   │   ├── image_process.py        # Image preprocessing
│   │   ├── model_init.py           # vLLM model initialization
│   │   ├── multi_env_executor.py   # Chạy workers trong conda envs
│   │   ├── ngram_norepeat.py       # Ngram logits processor
│   │   │
│   │   └── 📂 engine/              # OCR engines
│   │       ├── base.py             # Base class cho engines
│   │       ├── deepseek_model.py   # DeepSeek OCR model
│   │       ├── build_linear.py     # MLP projector
│   │       ├── clip_sdpa.py        # CLIP vision model
│   │       └── sam_vary_sdpa.py    # SAM/VARY vision encoder
│   │
│   ├── 📂 models/                  # Database models
│   │   └── documents.py            # OCRJob model
│   │
│   ├── 📂 schemas/                 # Pydantic schemas
│   │   └── schemas.py              # API request/response models
│   │
│   ├── 📂 services/                # Business logic
│   │   ├── ocr_service.py          # OCR job processor
│   │   ├── document_consumer.py    # Create job từ message
│   │   ├── processor.py            # Batch processing
│   │   └── rabbitmq_publisher.py   # RabbitMQ publisher
│   │
│   ├── 📂 tasks/                   # Celery tasks
│   │   └── tasks.py                # Tất cả Celery tasks
│   │
│   └── 📂 utils/                   # Utilities
│       ├── utils.py                # PDF to images, validation
│       ├── minio_helper.py         # MinIO operations
│       ├── postprocess_md.py       # Markdown processing
│       ├── postprocess_json.py     # JSON processing
│       └── format_output.py        # Output formatting
│
├── 📂 workers/                     # OCR workers
│   ├── common.py                   # Shared utilities
│   ├── deepseek.py                 # DeepSeek worker (conda: Vllm)
│   ├── docling_worker.py           # Docling worker (conda: vllm_doc)
│   ├── mineru.py                   # MinerU worker (conda: mineru)
│   └── queue_consumer.py           # RabbitMQ consumer
│
└── 📂 wheels/                      # Pre-built wheels
    └── vllm-0.8.5+cu118-*.whl      # vLLM for CUDA 11.8
```

---

## 📄 Chi tiết từng file

### 🚀 Entry Points

| File | Tác dụng |
|------|----------|
| `start_api.sh` | Khởi động FastAPI server trên port 8001 với auto-reload |
| `start_worker.sh` | Khởi động Celery worker lắng nghe queue `celery` |
| `start_consumer.sh` | Khởi động RabbitMQ consumer lắng nghe queue `queue_uploads` |

### 📂 app/

| File | Tác dụng |
|------|----------|
| `main.py` | FastAPI entry point, đăng ký routes, startup events |
| `config.py` | Load tất cả config từ `.env`: model paths, MinIO, RabbitMQ, Redis, DB |

### 📂 app/api/routes/

| File | Tác dụng |
|------|----------|
| `ocr.py` | API endpoints: `/status/{job_id}`, `/result/{job_id}`, `/job/{job_id}`, `/download/{job_id}/{file_type}` |

### 📂 app/core/

| File | Tác dụng |
|------|----------|
| `celery_app.py` | Cấu hình Celery với RabbitMQ broker + Redis backend |
| `database.py` | SQLAlchemy engine + SessionLocal factory |
| `image_process.py` | DeepseekOCRProcessor: resize, normalize, skew correction |
| `model_init.py` | Initialize vLLM engine với DeepSeek model |
| `multi_env_executor.py` | Chạy OCR workers trong các conda environments khác nhau |
| `ngram_norepeat.py` | Custom logits processor ngăn ngram lặp lại |

### 📂 app/core/engine/

| File | Tác dụng |
|------|----------|
| `base.py` | Abstract base class `BaseOCREngine` cho tất cả engines |
| `deepseek_model.py` | DeepSeek OCR model integration với vLLM |
| `build_linear.py` | MLP projector cho vision-language models |
| `clip_sdpa.py` | CLIP vision model với Scaled Dot-Product Attention |
| `sam_vary_sdpa.py` | SAM/VARY vision encoder |

### 📂 app/models/

| File | Tác dụng |
|------|----------|
| `documents.py` | SQLAlchemy model `OCRJob` + enum `JobStatus` (PENDING, RUNNING, SUCCESS, FAILED) |

### 📂 app/schemas/

| File | Tác dụng |
|------|----------|
| `schemas.py` | Pydantic models: `JobStatusResponse`, `JobResultResponse`, `OCRJobCreate`, etc. |

### 📂 app/services/

| File | Tác dụng |
|------|----------|
| `ocr_service.py` | `process_job_with_multi_env()` - Gọi worker trong conda env, upload results |
| `document_consumer.py` | `create_ocr_job_from_minio_message()` - Tạo job từ RabbitMQ message |
| `processor.py` | Batch preprocessing, GPU inference với Tesseract fallback |
| `rabbitmq_publisher.py` | `publish_job_finished()` - Gửi notification đến `queue_finished` |

### 📂 app/tasks/

| File | Tác dụng |
|------|----------|
| `tasks.py` | Celery tasks: `consume_minio_document_message_task`, `process_ocr_from_minio_task`, `process_ocr_document_task` |

### 📂 app/utils/

| File | Tác dụng |
|------|----------|
| `utils.py` | `pdf_to_images_high_quality()`, `apply_regex_heuristics()`, `validate_financial_rows()` |
| `minio_helper.py` | MinIOHelper class: `download_input()`, `upload_result()`, `upload_job_results()` |
| `postprocess_md.py` | `process_ocr_output()`, `upload_to_minio()`, `draw_bounding_boxes()` |
| `postprocess_json.py` | `process_ocr_to_blocks()` - Parse markdown thành structured blocks |
| `format_output.py` | Format output với metadata, save JSON |

### 📂 workers/

| File | Tác dụng |
|------|----------|
| `queue_consumer.py` | RabbitMQ consumer lắng nghe `queue_uploads`, dispatch Celery tasks |
| `common.py` | Shared utilities: `clean_markdown()`, `process_ocr_to_blocks()`, `save_outputs()` |
| `deepseek.py` | DeepSeek OCR worker - chạy trong conda env `Vllm` |
| `docling_worker.py` | Docling OCR worker - chạy trong conda env `vllm_doc` |
| `mineru.py` | MinerU OCR worker - chạy trong conda env `mineru` |

---

## ⚡ Cài đặt & Chạy

### Yêu cầu

- Python 3.10+
- CUDA 11.8+ (GPU)
- Docker & Docker Compose
- Conda (cho multi-environment)

### 1. Clone & Setup

```bash
git clone <repo-url>
cd ocr_services

# Copy config
cp .env.example .env
# Edit .env với các giá trị phù hợp
```

### 2. Khởi động Infrastructure

```bash
docker-compose -f docker-compose.infra.yml up -d
```

Kiểm tra:
- RabbitMQ: http://localhost:15672 (guest/guest)
- MinIO: http://localhost:9001 (minio/minio123)

### 3. Chạy Services (3 terminal)

**Terminal 1 - API Server:**
```bash
source ./start_api.sh
# → FastAPI running at http://localhost:8001
```

**Terminal 2 - Celery Worker:**
```bash
source ./start_worker.sh
# → Worker listening on queue 'celery'
```

**Terminal 3 - Queue Consumer:**
```bash
source ./start_consumer.sh
# → Consumer listening on queue 'queue_uploads'
```
.

---

## 🌐 API Endpoints

| Method | Endpoint | Mô tả |
|--------|----------|-------|
| GET | `/api/v1/ocr/status/{job_id}` | Lấy status của job |
| GET | `/api/v1/ocr/result/{job_id}` | Lấy kết quả OCR (markdown) |
| GET | `/api/v1/ocr/job/{job_id}` | Lấy thông tin chi tiết job |
| GET | `/api/v1/ocr/download/{job_id}/{file_type}` | Download file (md/json) |

### Ví dụ Response

**GET /api/v1/ocr/status/{job_id}**
```json
{
  "job_id": "12d2d3c7-3e09-48cf-ada8-82a5bfcfd691",
  "status": "success",
  "created_at": "2026-01-23T16:02:46Z",
  "updated_at": "2026-01-23T16:03:20Z"
}
```

---

## ⚙️ Cấu hình

### .env Variables

```bash
# === MODEL ===
MODEL_PATH=/path/to/deepseek-ocr-model
OCR_ENGINE=deepseek  # deepseek | mineru | docling

# === MinIO ===
MINIO_ENDPOINT=http://localhost:9000
MINIO_ACCESS_KEY=minio
MINIO_SECRET_KEY=minio123
MINIO_INPUT_BUCKET=document-uploads
MINIO_OUTPUT_BUCKET=ocr-results

# === RabbitMQ ===
RABBIT_URL=amqp://guest:guest@localhost:5672/
RABBIT_QUEUE_UPLOADS=queue_uploads
RABBIT_QUEUE_FINISHED=queue_finished

# === Redis ===
REDIS_URL=redis://:password@localhost:6379/0

# === Database ===
DATABASE_URL=postgresql://user:pass@localhost:5432/ocr_db

# === Paths ===
UPLOAD_PATH=./uploads
OUTPUT_PATH=./outputs
```

---

## 🐳 Docker

### Build & Run

```bash
# Build image
docker build -t ocr-service .

# Run với docker-compose
docker-compose -f docker-compose.services.yml up -d
```

---

## 📊 RabbitMQ Queues

| Queue | Producer | Consumer | Message |
|-------|----------|----------|---------|
| `queue_uploads` | External Service | `queue_consumer.py` | `{document_id, filename, minio_object_name}` |
| `queue_finished` | `rabbitmq_publisher.py` | External Service | `{job_id, status, result_urls, error}` |
| `celery` | Consumer/Tasks | Celery Worker | Celery task messages |

---

## 📦 MinIO Buckets

| Bucket | Mô tả |
|--------|-------|
| `document-uploads` | PDF input từ external service |
| `ocr-results` | Kết quả OCR (markdown, json, images) |

### Cấu trúc output

```
ocr-results/{job_id}/
├── {job_id}.md          # Markdown output
├── {job_id}.json        # Structured JSON (blocks)
└── images/
    ├── 0_0.jpg          # Image từ trang 0
    ├── 0_1.jpg
    ├── 1_0.jpg          # Image từ trang 1
    └── ...
```

---

## 🔧 OCR Engines

| Engine | Conda Env | Đặc điểm |
|--------|-----------|----------|
| DeepSeek | `Vllm` | Chính xác nhất, hỗ trợ LaTeX, chậm hơn |
| MinerU | `mineru` | Nhanh, tốt cho tài liệu đơn giản |
| Docling | `vllm_doc` | Cân bằng giữa tốc độ và độ chính xác |

---

## 📝 License

MIT License

---

## 👥 Team

EOV AI Team - 2026
