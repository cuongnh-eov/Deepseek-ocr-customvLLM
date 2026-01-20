"""
vLLM Direct Integration - Embedded in Python (No Separate Server)
Adapted from MinerU's vLLM utilities for direct inference
"""

import os
import logging
from typing import Optional, List
from loguru import logger

from app.core.vllm_config import DirectvLLMEngine, get_vllm_engine, vllm_config


class vLLMOCREngine:
    """
    Direct vLLM-based OCR Engine
    Runs vLLM inference directly (embedded, no server)
    """
    
    def __init__(self, model_path: str = None, **kwargs):
        """
        Initialize OCR engine with vLLM
        
        Args:
            model_path: Model path (uses VLLM_MODEL_PATH if not provided)
            **kwargs: Additional vLLM initialization arguments
        """
        model_path = model_path or os.getenv('VLLM_MODEL_PATH', '')
        
        if not model_path:
            raise ValueError("model_path required or set VLLM_MODEL_PATH environment variable")
        
        self.model_path = model_path
        self.engine = DirectvLLMEngine(model_path, **kwargs)
        logger.info(f"✅ vLLM OCR Engine initialized with model: {model_path}")
    
    def ocr_from_text(
        self,
        text: str,
        prompt_template: str = None,
        **kwargs
    ) -> str:
        """
        Run OCR/understanding task on text using vLLM
        
        Args:
            text: Input text to process
            prompt_template: Template for prompt (if None, uses default)
            **kwargs: Additional generation parameters
        
        Returns:
            Generated response
        """
        if prompt_template is None:
            prompt_template = "<image>\n<|grounding|>Convert the document to markdown."
        
        full_prompt = prompt_template.replace("{text}", text)
        
        logger.info(f"Running vLLM OCR inference...")
        response = self.engine.generate(full_prompt, **kwargs)
        
        return response
    
    def batch_ocr(
        self,
        texts: List[str],
        prompt_template: str = None,
        **kwargs
    ) -> List[str]:
        """
        Batch OCR processing using vLLM
        
        Args:
            texts: List of texts to process
            prompt_template: Template for prompts
            **kwargs: Additional generation parameters
        
        Returns:
            List of generated responses
        """
        if prompt_template is None:
            prompt_template = "<image>\n<|grounding|>Convert the document to markdown."
        
        prompts = [prompt_template.replace("{text}", text) for text in texts]
        
        logger.info(f"Running batch vLLM OCR inference on {len(texts)} texts...")
        responses = self.engine.generate_batch(prompts, **kwargs)
        
        return responses
    
    def shutdown(self):
        """Cleanup"""
        self.engine.shutdown()


# Convenience functions
def create_ocr_engine(model_path: str = None, **kwargs) -> vLLMOCREngine:
    """Create vLLM OCR engine"""
    return vLLMOCREngine(model_path, **kwargs)


def get_ocr_engine(model_path: str = None, **kwargs) -> vLLMOCREngine:
    """Get or create singleton vLLM OCR engine"""
    if not hasattr(get_ocr_engine, '_engine'):
        model_path = model_path or os.getenv('VLLM_MODEL_PATH', '')
        if not model_path:
            raise ValueError("model_path required or set VLLM_MODEL_PATH environment variable")
        get_ocr_engine._engine = vLLMOCREngine(model_path, **kwargs)
    return get_ocr_engine._engine
