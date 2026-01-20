# Multi-Environment OCR System - Hướng dẫn sử dụng

## 📋 Tổng quan

Hệ thống OCR với 3 models chạy trong 3 conda environments riêng biệt:

| Model | Conda Environment | Mô tả | GPU Memory | Tốc độ |
|-------|------------------|-------|------------|---------|
| **DeepSeek** | `Vllm` | vLLM + GPU, chi tiết, accuracy cao | 6-8GB | Trung bình |
| **MinerU** | `mineru` | CLI-based, tối ưu cho docs lớn | 2-3GB | Nhanh |
| **Docling** | `vllm_doc` | vLLM + GPU, balanced | 1-2GB | Nhanh |

## 🚀 Setup

### Bước 1: Tạo Conda Environments

```bash
cd /home/cuongnh/cuong/ocr_services
chmod +x setup_multi_env.sh
./setup_multi_env.sh
```

Script sẽ:
- Sử dụng 3 conda environments có sẵn: `Vllm`, `vllm_doc`, `mineru`
- Cài đặt dependencies cho từng environment
- Verify installations

### Bước 2: Cấu hình .env

File `.env` đã có sẵn, không cần sửa gì thêm. Chỉ cần đảm bảo:

```env
# Model paths (nếu cần)
MODEL_PATH=/home/cuongnh/PycharmProjects/TTTS_01/DeepSeek-OCRR

# Upload paths
UPLOAD_PATH=./uploads
OUTPUT_PATH=./outputs
```

### Bước 3: Start Infrastructure

```bash
# Start PostgreSQL, RabbitMQ, Redis, MinIO
docker-compose -f docker-compose.infra.yml up -d

# Check status
docker-compose -f docker-compose.infra.yml ps
```

### Bước 4: Start API Server

```bash
# Activate vào Vllm environment
conda activate Vllm

# Start FastAPI
python -m app.main
# hoặc
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

API sẽ chạy tại: http://localhost:8001

### Bước 5: Start Celery Worker

**Terminal mới:**

```bash
# Activate vào Vllm environment
conda activate Vllm

# Start Celery worker
celery -A app.core.celery_app worker --loglevel=info
```

## 📡 API Endpoints

### 1. Upload với lựa chọn model

**POST** `/api/v1/ocr/upload-with-model`

```bash
# Auto select (>2MB: mineru, <2MB: deepseek)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=auto"

# DeepSeek (chi tiết, accurate)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=deepseek"

# MinerU (nhanh, tối ưu docs lớn)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=mineru"

# Docling (balanced)
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=docling"
```

**Response:**
```json
{
  "job_id": "abc123...",
  "status": "QUEUED",
  "message": "Tài liệu đã được tiếp nhận. Model: DEEPSEEK"
}
```

### 2. Kiểm tra trạng thái

**GET** `/api/v1/ocr/status/{job_id}`

```bash
curl http://localhost:8001/api/v1/ocr/status/abc123...
```

### 3. Lấy kết quả

**GET** `/api/v1/ocr/result/{job_id}`

```bash
curl http://localhost:8001/api/v1/ocr/result/abc123...
```

### 4. Kiểm tra conda environments

**GET** `/api/v1/ocr/check-environments`

```bash
curl http://localhost:8001/api/v1/ocr/check-environments
```

**Response:**
```json
{
  "status": "checked",
  "environments": {
    "vllm (deepseek)": true,
    "vllm_doc (docling)": true,
    "mineru": true
  },
  "all_ready": true
}
```

### 5. Upload thông thường (auto-detect)

**POST** `/api/v1/ocr/upload`

```bash
curl -X POST "http://localhost:8001/api/v1/ocr/upload" \
     -F "file=@document.pdf"
```

## 🔧 Kiến trúc hệ thống

```
┌─────────────────────────────────────────────────────────────┐
│                     FastAPI Server                          │
│                   (Main Environment)                        │
└─────────────────┬───────────────────────────────────────────┘
                  │
                  ▼
         ┌────────────────┐
         │  Celery Queue  │
         │   (RabbitMQ)   │
         └────────┬───────┘
                  │
                  ▼
         ┌────────────────────┐
         │  Celery Worker     │
         │  (Task Scheduler)  │
         └────────┬───────────┘
                  │
                  ▼
      ┌───────────────────────────┐
      │ Multi-Env Executor        │
      │ (Subprocess Manager)      │
      └─┬─────────┬──────────┬────┘
        │         │          │
        ▼         ▼          ▼
   ┌─────┐   ┌───────┐  ┌────────┐
   │vllm │   │vllm_doc│ │mineru  │
   │     │   │        │  │        │
   │Deep │   │Docling│  │MinerU  │
   │Seek │   │       │  │        │
   └─────┘   └───────┘  └────────┘
```

## 📁 Cấu trúc files mới

```
ocr_services/
├── app/
│   ├── api/
│   │   └── routes/
│   │       ├── ocr.py                    # ✅ Updated (thêm endpoints mới)
│   │       └── ocr_enhanced.py           # ✅ New (backup reference)
│   ├── core/
│   │   └── multi_env_executor.py         # ✅ New (executor chính)
│   ├── services/
│   │   └── ocr_service_multi_env.py      # ✅ New (service layer)
│   └── tasks/
│       └── tasks.py                       # ✅ Updated (thêm task mới)
├── scripts/
│   ├── worker_deepseek.py                # ✅ New (DeepSeek worker)
│   ├── worker_mineru.py                  # ✅ New (MinerU worker)
│   └── worker_docling.py                 # ✅ New (Docling worker)
├── setup_multi_env.sh                    # ✅ New (setup script)
└── README_MULTI_ENV.md                   # ✅ New (this file)
```

## 🧪 Testing

### Test 1: Kiểm tra environments

```bash
curl http://localhost:8001/api/v1/ocr/check-environments
```

Kết quả mong đợi: tất cả environments = true

### Test 2: Upload file nhỏ với DeepSeek

```bash
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@small.pdf" \
     -F "model=deepseek"
```

### Test 3: Upload file lớn với MinerU

```bash
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@large.pdf" \
     -F "model=mineru"
```

### Test 4: Auto mode

```bash
curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \
     -F "file=@document.pdf" \
     -F "model=auto"
```

## 🐛 Troubleshooting

### Lỗi: Conda environment not found

```bash
# Kiểm tra environments có sẵn
conda env list | grep -E "Vllm|vllm_doc|mineru"

# Nếu thiếu package, cài thêm:
conda activate Vllm
pip install <missing_package>
```

### Lỗi: Worker script not found

```bash
# Kiểm tra scripts
ls -la scripts/worker_*.py

# Chmod nếu cần
chmod +x scripts/worker_*.py
```

### Lỗi: Subprocess execution failed

```bash
# Check conda init
conda init bash
source ~/.bashrc

# Test manual
source $(conda info --base)/etc/profile.d/conda.sh
conda activate Vllm
python scripts/worker_deepseek.py /tmp/test_config.json
```

### Lỗi: GPU not available

```bash
# Check CUDA
nvidia-smi

# Test trong conda env
conda activate Vllm
python -c "import torch; print(torch.cuda.is_available())"
```

## 📊 Logs

### API logs
```bash
# stdout
tail -f nohup.out

# hoặc trong terminal nơi chạy uvicorn
```

### Celery logs
```bash
# stdout từ celery worker terminal
```

### Worker logs
```bash
# Logs được in trong celery worker output
# với prefix [DeepSeek Worker], [MinerU Worker], [Docling Worker]
```

## 🎯 Best Practices

### 1. Chọn model phù hợp

- **File < 2MB, cần chi tiết**: DeepSeek
- **File > 2MB, cần tốc độ**: MinerU
- **Balanced, GPU limited**: Docling
- **Không chắc**: Auto mode

### 2. Resource management

```bash
# Monitor GPU
watch -n 1 nvidia-smi

# Monitor processes
ps aux | grep python

# Monitor disk
df -h
```

### 3. Restart services

```bash
# Restart API
pkill -f "uvicorn app.main"
conda activate Vllm && python -m app.main

# Restart Celery
pkill -f "celery.*worker"
conda activate Vllm && celery -A app.core.celery_app worker --loglevel=info

# Restart infrastructure
docker-compose -f docker-compose.infra.yml restart
```

## 📞 Support

Nếu có vấn đề, check:
1. Logs từ API server
2. Logs từ Celery worker
3. Worker script outputs
4. Conda environments: `conda env list`
5. Docker containers: `docker-compose ps`

## ✅ Checklist

- [ ] Setup conda environments (`./setup_multi_env.sh`)
- [ ] Start infrastructure (`docker-compose up -d`)
- [ ] Start API server (`python -m app.main`)
- [ ] Start Celery worker (`celery -A app.core.celery_app worker`)
- [ ] Test `/check-environments` endpoint
- [ ] Test upload with each model
- [ ] Check results in MinIO

---

**Happy OCR Processing! 🎉**
