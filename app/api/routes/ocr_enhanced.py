"""
Enhanced OCR API Route - Support Multi-Model với Conda Environments
Thêm endpoint upload với lựa chọn model
"""

from typing import Optional
from fastapi import Form, Query
from enum import Enum


class OCRModelType(str, Enum):
    """Các loại model OCR có sẵn"""
    AUTO = "auto"
    DEEPSEEK = "deepseek"
    MINERU = "mineru"
    DOCLING = "docling"


# Import thêm vào ocr.py
from app.core.multi_env_executor import get_multi_env_executor


# Thêm endpoint mới này vào ocr_router trong ocr.py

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
            # Lưu thông tin model vào metadata (nếu có field)
            # metadata={"model": selected_model}
        )
        db.add(new_job)
        db.commit()
        
    except Exception as e:
        if os.path.exists(saved_pdf_path):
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
