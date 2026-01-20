"""
MinIO Helper Functions - Xử lý download file từ MinIO

Hỗ trợ:
1. Download file từ MinIO
2. List files in bucket
3. Check file exists
4. Upload file to MinIO
"""

import os
import logging
from pathlib import Path
from typing import Optional, List
from minio import Minio
from app.config import (
    MINIO_ENDPOINT, 
    MINIO_ACCESS_KEY, 
    MINIO_SECRET_KEY, 
    MINIO_BUCKET_NAME
)

_log = logging.getLogger(__name__)


class MinIOHelper:
    """Helper class cho MinIO operations"""
    
    def __init__(self):
        """Initialize MinIO client"""
        self.endpoint = MINIO_ENDPOINT.replace("http://", "").replace("https://", "")
        self.client = Minio(
            self.endpoint,
            access_key=MINIO_ACCESS_KEY,
            secret_key=MINIO_SECRET_KEY,
            secure=False
        )
        self.bucket = MINIO_BUCKET_NAME
    
    def download_file(self, object_name: str, local_path: str) -> bool:
        """
        Download file từ MinIO
        
        Args:
            object_name: Path trong MinIO (e.g. "job_id/document.pdf")
            local_path: Đường dẫn local để lưu file (e.g. "./uploads/temp.pdf")
            
        Returns:
            True nếu thành công, False nếu lỗi
            
        Example:
            >>> helper = MinIOHelper()
            >>> helper.download_file("job_123/input.pdf", "./uploads/input.pdf")
            True
        """
        try:
            # Tạo thư mục nếu chưa tồn tại
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            
            _log.info(f"📥 Downloading from MinIO: {object_name} → {local_path}")
            
            self.client.fget_object(
                self.bucket,
                object_name,
                local_path
            )
            
            _log.info(f"✅ Downloaded successfully: {local_path}")
            return True
            
        except Exception as e:
            _log.error(f"❌ Failed to download {object_name}: {e}")
            return False
    
    def file_exists(self, object_name: str) -> bool:
        """
        Kiểm tra file tồn tại trên MinIO
        
        Args:
            object_name: Path trong MinIO
            
        Returns:
            True nếu tồn tại, False nếu không
        """
        try:
            self.client.stat_object(self.bucket, object_name)
            return True
        except Exception as e:
            _log.debug(f"File not found: {object_name}")
            return False
    
    def list_files(self, prefix: str = "") -> List[str]:
        """
        List files in MinIO bucket với prefix
        
        Args:
            prefix: Tiền tố (e.g. "job_123/")
            
        Returns:
            List tên file
            
        Example:
            >>> helper.list_files("job_123/")
            ['job_123/input.pdf', 'job_123/output.json', ...]
        """
        try:
            files = []
            objects = self.client.list_objects(self.bucket, prefix=prefix, recursive=True)
            for obj in objects:
                files.append(obj.object_name)
            return files
        except Exception as e:
            _log.error(f"❌ Failed to list files: {e}")
            return []
    
    def upload_file(self, local_path: str, object_name: str) -> bool:
        """
        Upload file lên MinIO
        
        Args:
            local_path: Đường dẫn file local
            object_name: Path trong MinIO để lưu
            
        Returns:
            True nếu thành công
        """
        try:
            if not os.path.exists(local_path):
                _log.error(f"File not found: {local_path}")
                return False
            
            file_size = os.path.getsize(local_path)
            _log.info(f"📤 Uploading to MinIO: {local_path} → {object_name}")
            
            self.client.fput_object(
                self.bucket,
                object_name,
                local_path
            )
            
            _log.info(f"✅ Uploaded successfully: {object_name}")
            return True
            
        except Exception as e:
            _log.error(f"❌ Failed to upload: {e}")
            return False


# Singleton instance
_minio_helper = None


def get_minio_helper() -> MinIOHelper:
    """Get MinIO helper instance (singleton)"""
    global _minio_helper
    if _minio_helper is None:
        _minio_helper = MinIOHelper()
    return _minio_helper
