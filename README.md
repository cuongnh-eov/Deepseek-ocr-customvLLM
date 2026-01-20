# 🚀 Multi-Environment OCR System

Hệ thống OCR phân tán với 3 engines (DeepSeek, MinerU, Docling) chạy trong các conda environments riêng biệt.

## 🎯 Tính năng

- **3 OCR Engines**: DeepSeek (accurate), MinerU (fast), Docling (balanced)
- **Multi-Environment**: Mỗi engine chạy trong conda env riêng biệt
- **Auto-Selection**: Tự động chọn engine phù hợp dựa vào file size
- **Distributed Processing**: Celery + RabbitMQ + MinIO
- **Async Jobs**: FastAPI + Celery worker pattern
- **GPU Optimized**: CUDA 11.8, vLLM, Flash-Attention
- **LaTeX Support**: Nhận diện công thức toán học
- **Layout Aware**: Duy trì cấu trúc tài liệu

## 🏗 Tech Stack

| Layer | Tech |
|-------|------|
| Backend | FastAPI, Celery |
| AI/ML | DeepSeek-OCR, MinerU, Docling, vLLM, PyTorch |
| Queue | RabbitMQ, Redis |
| Storage | MinIO, PostgreSQL |
| DevOps | Docker, Conda Environments |

## ⚡ Quick Start (Multi-Environment)

### 🚀 Setup trong 3 bước

```bash
# Bước 1: Kiểm tra hệ thống
./preflight_check.sh

# Bước 2: Setup conda environments (chỉ chạy 1 lần)
./setup_multi_env.sh

# Bước 3: Start tất cả services
./quickstart.sh
```

### 📡 Hoặc thủ công:

**Terminal 1 - Infrastructure:**
```bash
docker-compose -f docker-compose.infra.yml up -d
```

**Terminal 2 - API Server:**
```bash
conda activate Vllm
python -m app.main
# API: http://localhost:8001
```

**Terminal 3 - Celery Worker:**
```bash
conda activate Vllm
celery -A app.core.celery_app worker --loglevel=info
```

**Terminal 4 - Test:**
```bash
./test_multi_env.sh
```

## 📚 Documentation

- **[SUMMARY.md](SUMMARY.md)** - ⭐ Bắt đầu từ đây! Tóm tắt ngắn gọn
- **[README_MULTI_ENV.md](README_MULTI_ENV.md)** - Hướng dẫn chi tiết đầy đủ
- **[ARCHITECTURE.md](ARCHITECTURE.md)** - Giải thích kiến trúc sâu
- **Swagger UI:** http://localhost:8001/docs

## 🎯 3 OCR Engines

| Engine | Conda Env | GPU Memory | Speed | Best For |
|--------|-----------|------------|-------|----------|
| **DeepSeek** | `Vllm` | 6-8GB | ⭐⭐⭐ | Small PDFs, High accuracy |
| **MinerU** | `mineru` | 2-3GB | ⭐⭐⭐⭐⭐ | Large PDFs, Speed priority |
| **Docling** | `vllm_doc` | 1-2GB | ⭐⭐⭐⭐ | Balanced performance |

## 🔌 API Endpoints

### Upload với lựa chọn model
```bash
# Auto mode (tự động chọn)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=auto"

# DeepSeek (chi tiết)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=deepseek"

# MinerU (nhanh)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=mineru"

# Docling (balanced)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=docling"
```

### Kiểm tra conda environments
```bash
curl http://localhost:8001/api/v1/ocr/check-environments
```

### Kiểm tra status
```bash
curl http://localhost:8001/api/v1/ocr/status/{job_id}
```

### Lấy kết quả
```bash
curl http://localhost:8001/api/v1/ocr/result/{job_id}
```

## 📁 Project Structure

```
ocr_services/
├── app/
│   ├── api/routes/ocr.py              # ✅ API endpoints (updated)
│   ├── core/
│   │   ├── multi_env_executor.py      # ✅ NEW: Multi-env manager
│   │   ├── engine/                     # OCR engines
│   │   │   ├── deepseek_engine.py
│   │   │   ├── mineru_engine.py
│   │   │   └── docling_engine.py
│   │   └── ...
│   ├── services/
│   │   ├── ocr_service.py             # Original service
│   │   └── ocr_service_multi_env.py   # ✅ NEW: Multi-env service
│   └── tasks/tasks.py                  # ✅ Celery tasks (updated)
├── scripts/
│   ├── worker_deepseek.py             # ✅ NEW: DeepSeek worker
│   ├── worker_mineru.py               # ✅ NEW: MinerU worker
│   └── worker_docling.py              # ✅ NEW: Docling worker
├── setup_multi_env.sh                 # ✅ NEW: Setup script
├── test_multi_env.sh                  # ✅ NEW: Test script
├── preflight_check.sh                 # ✅ NEW: Pre-flight check
├── quickstart.sh                      # ✅ NEW: Quick start
├── SUMMARY.md                         # ✅ NEW: Quick summary
├── README_MULTI_ENV.md                # ✅ NEW: Detailed guide
└── ARCHITECTURE.md                    # ✅ NEW: Architecture docs
```

## ✅ Checklist

- [ ] Run `./preflight_check.sh` để kiểm tra requirements
- [ ] Run `./setup_multi_env.sh` để cài packages vào environments có sẵn
- [ ] Start infrastructure: `docker-compose -f docker-compose.infra.yml up -d`
- [ ] Start API server (Terminal 2): `conda activate Vllm && python -m app.main`
- [ ] Start Celery worker (Terminal 3): `conda activate Vllm && celery -A app.core.celery_app worker --loglevel=info`
- [ ] Test: `./test_multi_env.sh`
- [ ] Upload file: `curl -X POST ... -F "model=deepseek"`

## 🐛 Troubleshooting

### Conda environments not found
```bash
# Kiểm tra
conda env list | grep -E "Vllm|vllm_doc|mineru"

# Cài packages nếu thiếu
./setup_multi_env.sh
```

### Worker not executing
```bash
conda activate Vllm
python scripts/worker_deepseek.py /tmp/test_config.json
```

### GPU not available
```bash
nvidia-smi
conda activate Vllm
python -c "import torch; print(torch.cuda.is_available())"
```

## 📞 Support

Xem chi tiết trong:
- [SUMMARY.md](SUMMARY.md) - Bắt đầu từ đây
- [README_MULTI_ENV.md](README_MULTI_ENV.md) - Hướng dẫn đầy đủ
- [ARCHITECTURE.md](ARCHITECTURE.md) - Kiến trúc hệ thống

---

## 🎉 Features

### Old (Single Environment)
```bash
# Chỉ có 1 model
curl -X POST "http://localhost:8001/api/v1/ocr/upload" \
     -F "file=@document.pdf"
```

### New (Multi-Environment) ⭐
```bash
# Chọn được model
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=deepseek"
```

---

**Made with ❤️ by Copilot**

**Chúc bạn thành công! 🚀**

### Docker (Recommended)

```bash
# 1. Chuẩn bị .env
cp .env.example .env
# Edit .env với giá trị của bạn

# 2. Start infrastructure
docker-compose -f docker-compose.infra.yml up -d

# 3. Start services
docker-compose -f docker-compose.services.yml up -d

# 4. Check status
docker ps
docker logs -f ocr-worker
```

### Local Development

```bash
# Setup#
conda create -n ocr python=3.12 -y
conda activate ocr

# Install PyTorch
pip install torch==2.6.0+cu118 torchvision==0.21.0+cu118 \
    --index-url https://download.pytorch.org/whl/cu118

# Install vLLM wheel
pip install ./wheels/vllm-0.8.5+cu118-cp38-abi3-manylinux1_x86_64.whl

# Install deps
pip install -r requirements.txt

# Run
chmod +x run_ocr.sh
./run_ocr.sh
```

## 📡 Services

| Service | Port | Purpose |
|---------|------|---------|
| API | 8001 | FastAPI endpoint |
| RabbitMQ | 5672 | Message queue |
| RabbitMQ Console | 15672 | Web UI |
| Redis | 6379 | Cache |
| PostgreSQL | 5432 | Database |
| MinIO API | 9000 | Object storage |
| MinIO Console | 9001 | Web UI |

## 🔌 API Endpoints

```bash
# Docs
GET /docs

# Health
GET /health

# Upload file
POST /ocr/upload

# Check status
GET /ocr/status/{job_id}

# Get result
GET /ocr/result/{job_id}
```

## 📁 Project Structure

```
app/
├── main.py              # FastAPI entry
├── core/
│   ├── celery_app.py    # Celery config
│   ├── ocr_engine.py    # vLLM + DeepSeek
│   └── config.py        # Settings
├── services/            # Business logic
└── tasks/               # Celery tasks

docker-compose.infra.yml    # Infrastructure
docker-compose.services.yml # App services
.env                        # Configuration (secrets)
.env.example                # Configuration template
```

## ⚙️ Configuration

All config via `.env`:

```env
# Database
POSTGRES_USER=ocr_cuong
POSTGRES_PASSWORD=your_password
POSTGRES_DB=ocr_cuong_db

# Model
MODEL_PATH=/models/DeepSeek-OCRR

# Storage
MINIO_ENDPOINT=http://ocr-minio:9000
MINIO_ACCESS_KEY=rag_flow
MINIO_SECRET_KEY=your_secret_key

# Message Queue
RABBIT_URL=amqp://guest:guest@ocr-rabbit:5672/

# Cache
REDIS_URL=redis://:password@ocr-redis:6379/0
```

## 🐳 Docker Commands

```bash
# View logs
docker logs -f ocr-worker
docker logs -f ocr-api

# Check GPU
docker exec -it ocr-worker nvidia-smi

# Stop all
docker-compose -f docker-compose.services.yml down
docker-compose -f docker-compose.infra.yml down

# Clean everything (⚠️ removes data)
docker-compose -f docker-compose.infra.yml down -v
```

## 🎯 Usage Example

```python
import requests

# Upload file
files = {'file': open('document.pdf', 'rb')}
r = requests.post('http://localhost:8001/ocr/upload', files=files)
job_id = r.json()['job_id']

# Check status
r = requests.get(f'http://localhost:8001/ocr/status/{job_id}')
print(r.json())

# Get result
r = requests.get(f'http://localhost:8001/ocr/result/{job_id}')
markdown = r.json()['markdown']
```

## 📊 Performance

- Input: ~500 tokens/s
- Output: ~760 tokens/s  
- GPU Memory: ~8GB
- Supports: Multiple concurrent jobs (queue-based)

## 📄 License

MIT

## 👨‍💻 Author

Nguyen Huy Cuong