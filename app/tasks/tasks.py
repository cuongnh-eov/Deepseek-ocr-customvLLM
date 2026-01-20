import logging
import sys
import os
from app.core.celery_app import celery_app
from pathlib import Path
"""
Output của nó chỉ xuất hiện khi bạn gọi logger.info(), error(), warning(), debug()
 Bản thân dòng này không in gì cả.
"""
logger = logging.getLogger(__name__)

#Hàm task sẽ nhận thêm tham số self
#đăng ký hàm này như một task với tên "tasks.process_ocr_document" có quyền truy cập vào self 
@celery_app.task(bind=True, name="tasks.process_ocr_document")
def process_ocr_document_task(self, job_id: str):
    """
    Task Celery để điều phối xử lý OCR.
    """#
    try:
        # 1. Đảm bảo môi trường Python tìm thấy các module trong dự án
        project_root = os.getcwd() # get current working directory
        if project_root not in sys.path:
            sys.path.insert(0, project_root) #them thu mục vào đầu danh sách
            
        # 2. Import logic xử lý thực tế
        from app.services.ocr_service import process_one_job
        
        logger.info(f"=== [CELERY START] Nhận Job ID: {job_id} ===")
        
        # 3. Cập nhật trạng thái Task (tùy chọn - giúp hiển thị trên dashboard)
        self.update_state(state='PROGRESS', meta={'job_id': job_id})
        
        # 4. Gọi "trái tim" của hệ thống xử lý
        result = process_one_job(job_id)
        
        logger.info(f"=== [CELERY SUCCESS] Hoàn thành Job ID: {job_id} ===")
        return f"SUCCESS: {result}"
        
    except Exception as exc:
        # Ghi log chi tiết lỗi bao gồm cả dòng lỗi trong worker.py
        logger.error(f"CELERY ERROR] Lỗi khi thực hiện Job {job_id}: {exc}", exc_info=True)
        # Thông báo cho Celery rằng task này đã thất bại
        return f"FAILED: {str(exc)}"


@celery_app.task(bind=True, name="tasks.process_ocr_with_model")
def process_ocr_with_model_task(self, job_id: str, model: str):
    """
    📌 NEW TASK - Xử lý OCR với model được chỉ định
    Sử dụng Multi-Environment Executor để chạy trong conda env tương ứng
    
    Args:
        job_id: ID của job
        model: Tên model (deepseek, mineru, docling)
    """
    try:
        # Setup paths
        project_root = os.getcwd()
        if project_root not in sys.path:
            sys.path.insert(0, project_root)
        
        logger.info(f"=== [CELERY MULTI-ENV] Job ID: {job_id}, Model: {model} ===")
        
        # Update state
        self.update_state(state='PROGRESS', meta={'job_id': job_id, 'model': model})
        
        # Import dependencies
        from app.services.ocr_service_multi_env import process_job_with_multi_env
        
        # Execute trong conda environment tương ứng
        result = process_job_with_multi_env(job_id, model)
        
        logger.info(f"=== [CELERY MULTI-ENV SUCCESS] Job {job_id} completed ===")
        return f"SUCCESS: {result}"
        
    except Exception as exc:
        logger.error(
            f"[CELERY MULTI-ENV ERROR] Job {job_id}, Model {model}: {exc}", 
            exc_info=True
        )
        return f"FAILED: {str(exc)}"