"""
OCR Engine Factory - Rẽ nhánh cho Deepseek, MinerU, Docling (vLLM), hoặc Docling V2
Deepseek + MinerU chính (2 nhánh) → Docling vLLM / Docling V2 fallback khi lỗi
"""
import logging
from typing import Literal, Optional, Union
from app.core.engine.base import BaseOCRParser

_log = logging.getLogger(__name__)


def get_ocr_engine(engine_type: Literal["deepseek", "mineru", "docling", "docling-vllm", "ollama", "mineru-vllm"]) -> Optional[BaseOCRParser]:
    """
    Factory function để lấy OCR engine.
    
    Args:
        engine_type: "deepseek" (None), "mineru", "mineru-vllm" (MinerU + vLLM GPU), "docling-vllm" (custom), 
                     "ollama" (vLLM via Ollama), hoặc "docling" (v2)
        
    Returns:
        BaseOCRParser instance hoặc None nếu là deepseek
    """
    engine_type = engine_type.lower().strip()
    
    if engine_type == "deepseek":
        _log.info("[Factory] Deepseek engine selected (None - main pipeline)")
        return None
    
    elif engine_type == "mineru":
        from app.core.engine.mineru_engine import MineruEngine
        _log.info("[Factory] MinerU engine selected")
        return MineruEngine()
    
    elif engine_type in ["mineru-vllm", "mineru_vllm"]:
        from app.core.engine.mineru_vllm_integration import MinerUVLLMEngine
        _log.info("[Factory] MinerU+vLLM engine selected (GPU accelerated + KV Cache)")
        return MinerUVLLMEngine()
    
    elif engine_type in ["docling-vllm", "docling_vllm"]:
        from app.core.engine.docling_engine import DoclingVLLMEngine
        _log.info("[Factory] Docling+vLLM engine selected (optimized with KV cache)")
        return DoclingVLLMEngine()
    
    elif engine_type == "ollama":
        from app.core.engine.ollama_integration import OllamaDoclingEngine
        _log.info("[Factory] Docling+Ollama engine selected (vLLM via Ollama + GPU + KV Cache)")
        return OllamaDoclingEngine()
    
    elif engine_type == "docling":
        from app.core.engine.docling_engine_v2 import DoclingEngineV2
        _log.info("[Factory] Docling V2 engine selected (fallback)")
        return DoclingEngineV2()
    
    else:
        raise ValueError(f"Unknown engine: {engine_type}. Use 'deepseek', 'mineru', 'mineru-vllm', 'docling-vllm', 'ollama', or 'docling'")


class OCREngineFactory:
    """
    Factory class để quản lý OCR engines.
    Hỗ trợ multiple engines với instance caching.
    
    Flow: Deepseek/MinerU chính → Docling+vLLM (GPU optimized) → Docling V2 fallback
    """
    
    _engines = {}
    
    @classmethod
    def get_engine(cls, engine_type: Literal["deepseek", "mineru", "docling", "docling-vllm"]) -> Optional[BaseOCRParser]:
        """
        Lấy engine instance (cached).
        
        Args:
            engine_type: Loại engine - "deepseek" (None), "mineru", "docling-vllm" (vLLM), hoặc "docling" (V2)
            
        Returns:
            BaseOCRParser instance (hoặc None nếu là deepseek)
        """
        if engine_type not in cls._engines:
            cls._engines[engine_type] = get_ocr_engine(engine_type)
        return cls._engines[engine_type]
    
    @classmethod
    def is_deepseek(cls, engine_type: str) -> bool:
        """Kiểm tra xem engine type có phải Deepseek không"""
        return engine_type.lower().strip() == "deepseek"
    
    @classmethod
    def is_mineru(cls, engine_type: str) -> bool:
        """Kiểm tra xem engine type có phải MinerU không"""
        return engine_type.lower().strip() == "mineru"
    
    @classmethod
    def is_docling_vllm(cls, engine_type: str) -> bool:
        """Kiểm tra xem engine type có phải Docling+vLLM không"""
        engine = engine_type.lower().strip()
        return engine in ["docling-vllm", "docling_vllm"]
    
    @classmethod
    def is_docling(cls, engine_type: str) -> bool:
        """Kiểm tra xem engine type có phải Docling (V2) không"""
        return engine_type.lower().strip() == "docling"
    
    @classmethod
    def clear_cache(cls):
        """Xóa cache engines"""
        cls._engines.clear()
    
    @classmethod
    def list_available_engines(cls) -> list:
        """Liệt kê tất cả engines có sẵn"""
        return ["deepseek", "mineru", "docling-vllm", "docling"]
    
    @classmethod
    def get_fallback_engine(cls) -> Optional[BaseOCRParser]:
        """Lấy fallback engine (Docling+vLLM tối ưu, sau đó Docling V2)"""
        try:
            return cls.get_engine("docling-vllm")
        except:
            _log.warning("[Factory] Docling+vLLM not available, falling back to Docling V2")
            return cls.get_engine("docling")



