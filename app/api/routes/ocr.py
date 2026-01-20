import os
import uuid
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from enum import Enum
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Form
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
#
# --- IMPORT SCHEMAS ---
from app.schemas.schemas import (
    OCRResponse, 
    DocumentResponseSchema
)

from app.core.database import get_db
from app.models.documents import OCRJob, JobStatus
from app.config import UPLOAD_PATH, OUTPUT_PATH, MAX_UPLOAD_MB

#router chung cho tất cả endpoint OCR
ocr_router = APIRouter(prefix="/api/v1/ocr", tags=["OCR Documents"])


class OCRModelType(str, Enum):
    """Các loại model OCR có sẵn"""
    AUTO = "auto"
    DEEPSEEK = "deepseek"
    MINERU = "mineru"
    DOCLING = "docling"

def _safe_filename(name: str) -> str:
    return Path(name).name

# --- ENDPOINTS ---

@ocr_router.post("/upload", response_model=OCRResponse)
async def upload_document(
    file: UploadFile = File(...), 
    model: OCRModelType = OCRModelType.AUTO,
    db: Session = Depends(get_db)
):
    """
    Tiếp nhận file và đẩy vào hàng đợi.
    Sử dụng OCRResponse để validate đầu ra.
    
    Parameters:
    -----------
    file: UploadFile
        File PDF cần xử lý
    model: OCRModelType (optional, default: auto)
        Model để xử lý: auto, deepseek, mineru, docling
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ định dạng PDF.")

    job_id = uuid.uuid4().hex
    
    try:
        data = await file.read()
        size_mb = round(len(data) / (1024 * 1024), 2)
        
        if size_mb > MAX_UPLOAD_MB:
            raise HTTPException(status_code=413, detail=f"File quá lớn. Giới hạn: {MAX_UPLOAD_MB}MB")
        
        clean_name = _safe_filename(file.filename)

        # Đảm bảo thư mục tồn tại trước khi ghi
        os.makedirs(UPLOAD_PATH, exist_ok=True)
        saved_pdf_path = os.path.join(UPLOAD_PATH, f"{job_id}_{clean_name}")
        
        with open(saved_pdf_path, "wb") as f:
            f.write(data)
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi lưu file: {str(e)}")
    
    # Auto-detect model nếu chọn AUTO
    selected_model = model.value
    if selected_model == "auto":
        if size_mb > 2:
            selected_model = "mineru"
        else:
            selected_model = "deepseek"
    
    try:
        new_job = OCRJob(
            job_id=job_id,
            filename=clean_name,
            input_path=saved_pdf_path,
            file_size_mb=size_mb,
            status=JobStatus.QUEUED,
            created_at=datetime.now(timezone.utc),
            ocr_model=selected_model
        )
        db.add(new_job)
        db.commit()
    except Exception as e:
        if os.path.exists(saved_pdf_path):
            os.remove(saved_pdf_path)
        raise HTTPException(status_code=500, detail=f"Lỗi Database: {str(e)}")

    try:
        from app.tasks.tasks import process_ocr_with_model_task
        process_ocr_with_model_task.delay(job_id, selected_model)
    except Exception as e:
        new_job.status = JobStatus.FAILED
        new_job.error = f"Queue Error: {str(e)}"
        db.commit()
        raise HTTPException(status_code=500, detail="Không thể đẩy job vào hàng đợi.")

    return {
        "job_id": job_id,
        "status": JobStatus.QUEUED,
        "message": f"Tài liệu đã được tiếp nhận. Model: {selected_model.upper()}"
    }


@ocr_router.get("/result/{job_id}", response_model=DocumentResponseSchema)
def get_full_result(job_id: str, db: Session = Depends(get_db)):
    """
    Endpoint mới: Trả về kết quả OCR chi tiết dưới dạng Structured JSON 
    Dựa trên bộ Schema phức tạp bạn đã viết.
    """
    job = db.query(OCRJob).filter(OCRJob.job_id == job_id).first()
    
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy mã Job.")
    
    # Nếu job thành công, FastAPI sẽ tự động map dữ liệu từ DB (job) 
    # vào DocumentResponseSchema nhờ cấu hình from_attributes = True
    return job


@ocr_router.get("/status/{job_id}")
def get_job_status(job_id: str, db: Session = Depends(get_db)):
    """Kiểm tra trạng thái xử lý đơn giản"""
    job = db.query(OCRJob).filter(OCRJob.job_id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy mã Job.")
    
    return {
        "job_id": job.job_id,
        "status": job.status,
        "progress": {
            "num_pages": job.num_pages,
            "processing_time_sec": job.processing_time
        },
        "error": job.error
    }

from minio.deleteobjects import DeleteObject
from minio import Minio # Giả sử bạn dùng thư viện minio
from app.config import MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY, MINIO_BUCKET_NAME

# 📌 GỢI Ý: Import MinIOHelper từ minio_helper.py để sử dụng download
# from app.utils.minio_helper import get_minio_helper
# Khởi tạo client (nên để trong file config hoặc dependency)
endpoint = MINIO_ENDPOINT.replace("http://", "").replace("https://", "")

minio_client = Minio(
    endpoint,
    access_key=MINIO_ACCESS_KEY,
    secret_key=MINIO_SECRET_KEY,
    secure=False
)

@ocr_router.post("/process-from-minio", response_model=OCRResponse)
def process_file_from_minio(minio_object_path: str, db: Session = Depends(get_db)):
    """
    📌 NEW ENDPOINT - Nhận file từ MinIO để xử lý
    
    Cách dùng:
    POST /api/v1/ocr/process-from-minio
    Body: {"minio_object_path": "folder/document.pdf"}
    
    Flow:
    1. Download file từ MinIO → local temp directory
    2. Tạo OCRJob như bình thường
    3. Queue task để xử lý
    4. Return job_id
    
    📌 GỢI Ý IMPLEMENTATION:
    1. Import MinIOHelper: from app.utils.minio_helper import get_minio_helper
    2. Download file: helper = get_minio_helper(); helper.download_file(minio_object_path, local_path)
    3. Kiểm tra file download thành công
    4. Tạo OCRJob như upload endpoint
    5. Queue task như upload endpoint
    6. Return job_id
    
    Tương tự code trong upload_document():
    - job_id = uuid.uuid4().hex
    - new_job = OCRJob(...)
    - process_ocr_document_task.delay(job_id)
    - return OCRResponse
    """
    pass  # TODO: Implement


@ocr_router.delete("/documents/{id}")
def delete_document(id: str, db: Session = Depends(get_db)):
    """
    Xóa tài liệu:
    1. Tìm trong DB.
    2. Xóa tất cả object trên MinIO có prefix là Job ID.
    3. Xóa thư mục/file cục bộ (nếu có).
    4. Xóa bản ghi trong DB.
    """
    # 1. Kiểm tra tồn tại trong Database
    job = db.query(OCRJob).filter(OCRJob.job_id == id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Tài liệu không tồn tại trong Database.")

    # 2. XÓA TRÊN MINIO (Sử dụng MINIO_BUCKET_NAME đã import)
    try:
        # Prefix thường là ID của tài liệu/job
        prefix = f"{id}/"
        
        # Lấy danh sách tất cả file bên trong "thư mục" này
        objects_to_delete = minio_client.list_objects(
            MINIO_BUCKET_NAME, 
            prefix=prefix, 
            recursive=True
        )
        
        # Chuyển đổi danh sách để xóa hàng loạt
        delete_list = [DeleteObject(obj.object_name) for obj in objects_to_delete]
        
        if delete_list:
            # Lưu ý: remove_objects trả về một iterator, phải duyệt qua nó thì lệnh xóa mới thực thi
            errors = minio_client.remove_objects(MINIO_BUCKET_NAME, delete_list)
            for error in errors:
                print(f"lỗi khi xóa object {error.object_name} trên MinIO: {error}")
            print(f"Đã xóa các tệp trên MinIO tại prefix: {prefix}")
        else:
            print(f"Không tìm thấy tệp nào trên MinIO với prefix: {prefix}")

    except Exception as e:
        print(f"Lỗi kết nối hoặc xử lý MinIO: {str(e)}")

    # 3. XÓA TRÊN LOCAL STORAGE
    # Xóa thư mục output cục bộ
    if job.output_dir and os.path.exists(job.output_dir):
        try:
            shutil.rmtree(job.output_dir)
            print(f"Đã xóa thư mục cục bộ: {job.output_dir}")
        except Exception as e:
            print(f"Lỗi xóa output_dir: {e}")

    # Xóa file input cục bộ
    if job.input_path and os.path.exists(job.input_path):
        try:
            if os.path.isfile(job.input_path):
                os.remove(job.input_path)
                print(f"Đã xóa file input cục bộ: {job.input_path}")
        except Exception as e:
            print(f"Lỗi xóa input_path: {e}")

    # 4. XÓA TRONG DATABASE
    try:
        db.delete(job)
        db.commit()
        print(f"Đã xóa bản ghi Job ID {id} trong DB.")
    except Exception as e:
        db.rollback()
        print(f"Lỗi Database: {str(e)}")
        raise HTTPException(status_code=500, detail="Lỗi khi xóa dữ liệu trong Database.")

    return {
        "status": "success",
        "message": f"Dữ liệu của Job ID {id} đã được dọn dẹp sạch sẽ.",
        "details": {
            "minio_bucket": MINIO_BUCKET_NAME,
            "minio_prefix": f"{id}/"
        }
    }


@ocr_router.post("/upload-with-model", response_model=OCRResponse)
async def upload_document_with_model(
    file: UploadFile = File(...),
    model: OCRModelType = Form(OCRModelType.AUTO),
    db: Session = Depends(get_db)
):
    """
    📌 NEW ENDPOINT - Upload tài liệu với lựa chọn model
    
    Parameters:
    -----------
    file: UploadFile
        File PDF cần xử lý
    model: OCRModelType
        Model để xử lý:
        - auto: Tự động chọn (>2MB: mineru, <2MB: deepseek)
        - deepseek: DeepSeek vLLM (conda: vllm)
        - mineru: MinerU (conda: mineru)
        - docling: Docling vLLM (conda: vllm_doc)
    
    Returns:
    --------
    OCRResponse với job_id để theo dõi tiến trình
    
    Example:
    --------
    ```bash
    curl -X POST "http://localhost:8001/api/v1/ocr/upload-with-model" \\
         -F "file=@document.pdf" \\
         -F "model=deepseek"
    ```
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ định dạng PDF.")

    job_id = uuid.uuid4().hex
    
    try:
        # Read file
        data = await file.read()
        size_mb = round(len(data) / (1024 * 1024), 2)
        
        if size_mb > MAX_UPLOAD_MB:
            raise HTTPException(
                status_code=413, 
                detail=f"File quá lớn. Giới hạn: {MAX_UPLOAD_MB}MB"
            )
        
        clean_name = _safe_filename(file.filename)

        # Save file
        os.makedirs(UPLOAD_PATH, exist_ok=True)
        saved_pdf_path = os.path.join(UPLOAD_PATH, f"{job_id}_{clean_name}")
        
        with open(saved_pdf_path, "wb") as f:
            f.write(data)
        
        # Auto-detect model nếu chọn AUTO
        selected_model = model.value
        if selected_model == "auto":
            # Logic tự động chọn model
            if size_mb > 2:
                selected_model = "mineru"
            else:
                selected_model = "deepseek"
        
        # Create job với model info
        new_job = OCRJob(
            job_id=job_id,
            filename=clean_name,
            input_path=saved_pdf_path,
            file_size_mb=size_mb,
            status=JobStatus.QUEUED,
            created_at=datetime.now(timezone.utc),
            ocr_model=selected_model  # Lưu thông tin model
        )
        db.add(new_job)
        db.commit()
        
    except Exception as e:
        if 'saved_pdf_path' in locals() and os.path.exists(saved_pdf_path):
            os.remove(saved_pdf_path)
        raise HTTPException(status_code=500, detail=f"Lỗi lưu file: {str(e)}")

    try:
        # Push to queue với model info
        from app.tasks.tasks import process_ocr_with_model_task
        process_ocr_with_model_task.delay(job_id, selected_model)
        
    except Exception as e:
        new_job.status = JobStatus.FAILED
        new_job.error = f"Queue Error: {str(e)}"
        db.commit()
        raise HTTPException(
            status_code=500, 
            detail="Không thể đẩy job vào hàng đợi."
        )

    return {
        "job_id": job_id,
        "status": JobStatus.QUEUED,
        "message": f"Tài liệu đã được tiếp nhận. Model: {selected_model.upper()}"
    }


@ocr_router.get("/check-environments")
def check_conda_environments():
    """
    📌 UTILITY ENDPOINT - Kiểm tra các conda environments
    
    Returns:
    --------
    Dict với status của từng conda environment:
    - vllm: DeepSeek
    - vllm_doc: Docling
    - mineru: MinerU
    
    Example:
    --------
    ```bash
    curl http://localhost:8001/api/v1/ocr/check-environments
    ```
    """
    from app.core.multi_env_executor import get_multi_env_executor
    
    executor = get_multi_env_executor()
    envs = executor.check_conda_envs()
    
    return {
        "status": "checked",
        "environments": {
            "vllm (deepseek)": envs.get("vllm", False),
            "vllm_doc (docling)": envs.get("vllm_doc", False),
            "mineru": envs.get("mineru", False),
        },
        "all_ready": all(envs.values())
    }