"""
OCR Service với Multi-Environment Support
Xử lý OCR jobs trong các conda environments khác nhau
"""

import os
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any

from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.models.documents import OCRJob, JobStatus
from app.core.multi_env_executor import get_multi_env_executor
from app.config import OUTPUT_PATH, MINIO_ENDPOINT, MINIO_BUCKET_NAME

_log = logging.getLogger(__name__)


def get_db_session() -> Session:
    """Tạo session kết nối database."""
    return SessionLocal()


def update_job_status(db: Session, job: OCRJob, status: JobStatus, **kwargs) -> None:
    """Cập nhật trạng thái job vào DB."""
    for key, value in kwargs.items():
        if hasattr(job, key):
            setattr(job, key, value)
    
    job.status = status
    job.updated_at = datetime.now(timezone.utc)
    db.add(job)
    db.commit()


def process_job_with_multi_env(job_id: str, model: str) -> str:
    """
    Xử lý OCR job với model được chỉ định trong conda environment tương ứng
    
    Args:
        job_id: ID của job
        model: Tên model (deepseek, mineru, docling)
        
    Returns:
        Message về kết quả xử lý
    """
    db = get_db_session()
    job = db.get(OCRJob, job_id)
    
    if not job:
        _log.error(f"⚠️  Job {job_id} not found")
        db.close()
        return f"Job {job_id} not found"
    
    try:
        _log.info(f"🚀 Processing Job {job_id} with Model: {model.upper()}")
        
        # Update status to RUNNING
        update_job_status(db, job, JobStatus.RUNNING)
        
        # Setup output directory
        output_dir = os.path.join(OUTPUT_PATH, job_id)
        os.makedirs(output_dir, exist_ok=True)
        
        # Get executor
        executor = get_multi_env_executor()
        
        # Execute trong conda environment tương ứng
        _log.info(f"📦 Executing {model} in conda environment...")
        result = executor.execute_in_conda(
            engine_name=model,
            input_path=job.input_path,
            output_dir=output_dir,
            job_id=job_id
        )
        
        # Check result status
        if result.get("status") == "failed":
            raise RuntimeError(result.get("error", "Unknown error"))
        
        # Extract results
        blocks = result.get("blocks", [])
        total_pages = result.get("total_pages", 0)
        
        _log.info(f"✅ {model.upper()} completed. Blocks: {len(blocks)}, Pages: {total_pages}")
        
        # Save results to MinIO (tương tự như ocr_service.py)
        from app.utils.postprocess_md import upload_to_minio
        
        _log.info(f"🚀 Uploading results to MinIO...")
        upload_to_minio(output_dir, job_id)
        
        # Generate MinIO URLs
        base_url = f"{MINIO_ENDPOINT}/{MINIO_BUCKET_NAME}/{job_id}"
        minio_urls = {
            "markdown": f"{base_url}/{job_id}.md",
            "json": f"{base_url}/{job_id}.json"
        }
        
        # Update job status to SUCCESS
        update_job_status(
            db, job, JobStatus.SUCCESS,
            num_pages=total_pages,
            result_path=minio_urls['markdown'],
            minio_json_url=minio_urls['json']
        )
        
        # Send notification (optional)
        try:
            from app.services.publisher import send_finished_notification
            send_finished_notification(job_id)
        except Exception as e:
            _log.warning(f"⚠️  Failed to send notification: {e}")
        
        _log.info(f"✅ Job {job_id} completed successfully")
        return f"Job {job_id} completed with {model}"
        
    except Exception as e:
        _log.error(f"❌ Error processing Job {job_id}: {e}")
        import traceback
        traceback.print_exc()
        
        # Update job status to FAILED
        update_job_status(
            db, job, JobStatus.FAILED,
            error=str(e)
        )
        
        raise
        
    finally:
        # Cleanup input file
        if os.path.exists(job.input_path):
            os.remove(job.input_path)
            _log.info(f"🗑️  Cleaned up input file: {job.input_path}")
        
        db.close()
