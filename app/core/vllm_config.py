"""
vLLM Direct Integration - Extracted from MinerU
Runs vLLM embedded in Python (no separate server needed)
Manages GPU memory utilization, compute capability, and inference
"""

import os
import torch
from loguru import logger
from packaging import version
from typing import Optional, List, Dict, Any


def is_windows_environment() -> bool:
    """Check if running on Windows"""
    return os.name == 'nt'


def is_linux_environment() -> bool:
    """Check if running on Linux"""
    return os.name == 'posix' and 'linux' in os.sys.platform.lower()


def get_device() -> str:
    """Get device type (cuda, cpu, npu, etc)"""
    if torch.cuda.is_available():
        return "cuda"
    elif hasattr(torch, 'npu') and torch.npu.is_available():
        return "npu"
    else:
        return "cpu"


def get_vram(device: str = "cuda") -> int:
    """Get available VRAM in GB"""
    try:
        if device == "cuda" and torch.cuda.is_available():
            vram_bytes = torch.cuda.get_device_properties(0).total_memory
            return int(vram_bytes / (1024 ** 3))  # Convert to GB
        elif device == "npu" and hasattr(torch, 'npu') and torch.npu.is_available():
            return 32  # Default for NPU
    except Exception as e:
        logger.warning(f"Failed to get VRAM: {e}")
    return 0


def get_compute_capability() -> Optional[str]:
    """Get GPU compute capability (e.g., '8.0', '7.5')"""
    try:
        if torch.cuda.is_available():
            major, minor = torch.cuda.get_device_capability()
            return f"{major}.{minor}"
        elif hasattr(torch, 'npu') and torch.npu.is_available():
            return "8.0"  # Default for NPU
    except Exception as e:
        logger.warning(f"Failed to get compute capability: {e}")
    return None


def enable_custom_logits_processors() -> bool:
    """
    Determine if custom logits processors should be enabled
    Based on MinerU's enable_custom_logits_processors logic
    """
    try:
        from vllm import __version__ as vllm_version
    except ImportError:
        logger.warning("vLLM not installed, disabling custom_logits_processors")
        return False

    compute_capability = get_compute_capability()
    
    if not compute_capability:
        logger.info("CUDA not available, disabling custom_logits_processors")
        return False

    # Check VLLM_USE_V1 environment variable
    vllm_use_v1_str = os.getenv('VLLM_USE_V1', "1")
    vllm_use_v1 = int(vllm_use_v1_str) if vllm_use_v1_str.isdigit() else 1

    if vllm_use_v1 == 0:
        logger.info("VLLM_USE_V1 is set to 0, disabling custom_logits_processors")
        return False

    if version.parse(vllm_version) < version.parse("0.10.1"):
        logger.info(f"vllm version: {vllm_version} < 0.10.1, disabling custom_logits_processors")
        return False

    if version.parse(compute_capability) < version.parse("8.0"):
        if version.parse(vllm_version) >= version.parse("0.10.2"):
            logger.info(f"compute_capability: {compute_capability} < 8.0, but vllm >= 0.10.2, enabling custom_logits_processors")
            return True
        else:
            logger.info(f"compute_capability: {compute_capability} < 8.0 and vllm < 0.10.2, disabling")
            return False
    else:
        logger.info(f"compute_capability: {compute_capability} >= 8.0 and vllm >= 0.10.1, enabling custom_logits_processors")
        return True


def set_default_gpu_memory_utilization() -> float:
    """
    Calculate optimal GPU memory utilization
    Based on MinerU's set_default_gpu_memory_utilization logic
    """
    try:
        from vllm import __version__ as vllm_version
    except ImportError:
        logger.warning("vLLM not installed, using default 0.5 GPU memory utilization")
        return 0.5

    device = get_device()
    gpu_memory = get_vram(device)
    
    # For vLLM >= 0.11.0 with <= 8GB VRAM, use 0.7; otherwise 0.5
    if version.parse(vllm_version) >= version.parse("0.11.0") and gpu_memory <= 8:
        logger.info(f"vLLM {vllm_version}, GPU {gpu_memory}GB: Using 0.7 memory utilization")
        return 0.7
    else:
        logger.info(f"vLLM {vllm_version}, GPU {gpu_memory}GB: Using 0.5 memory utilization")
        return 0.5


def set_lmdeploy_backend(device_type: str = "cuda") -> str:
    """
    Determine optimal LMDeploy backend
    Based on MinerU's set_lmdeploy_backend logic
    """
    device_type = device_type.lower()
    
    if device_type in ["ascend", "maca", "camb"]:
        backend = "pytorch"
    elif device_type == "cuda":
        if not torch.cuda.is_available():
            raise ValueError("CUDA is not available.")
        
        if is_windows_environment():
            backend = "turbomind"
        elif is_linux_environment():
            compute_capability = get_compute_capability()
            if compute_capability and version.parse(compute_capability) >= version.parse("8.0"):
                backend = "pytorch"
            else:
                backend = "turbomind"
        else:
            raise ValueError("Unsupported operating system")
    else:
        raise ValueError(f"Unsupported device type: {device_type}")
    
    logger.info(f"LMDeploy backend for {device_type}: {backend}")
    return backend


class vLLMConfig:
    """vLLM configuration class"""
    
    def __init__(self):
        self.device = get_device()
        self.gpu_memory = get_vram(self.device)
        self.compute_capability = get_compute_capability()
        self.gpu_memory_utilization = set_default_gpu_memory_utilization()
        self.custom_logits_processors = enable_custom_logits_processors()
        self.dtype = os.getenv('VLLM_DTYPE', 'float16')
        self.max_model_len = int(os.getenv('VLLM_MAX_MODEL_LEN', 4096))
        self.port = int(os.getenv('VLLM_PORT', 30000))
        
        logger.info("vLLM Configuration:")
        logger.info(f"  Device: {self.device}")
        logger.info(f"  GPU Memory: {self.gpu_memory}GB")
        logger.info(f"  Compute Capability: {self.compute_capability}")
        logger.info(f"  GPU Memory Utilization: {self.gpu_memory_utilization}")
        logger.info(f"  Custom Logits Processors: {self.custom_logits_processors}")
        logger.info(f"  Data Type: {self.dtype}")
        logger.info(f"  Max Model Length: {self.max_model_len}")
        logger.info(f"  Port: {self.port}")


# Global config instance
vllm_config = vLLMConfig()


class DirectvLLMEngine:
    """
    Direct vLLM Engine - Embedded inference (no separate server)
    
    Usage:
        engine = DirectvLLMEngine(model_path="path/to/model")
        response = engine.generate("Your prompt here")
    """
    
    def __init__(self, model_path: str, **kwargs):
        """
        Initialize vLLM engine directly
        
        Args:
            model_path: Path to model or HuggingFace model ID
            **kwargs: Additional arguments for vLLM.LLM()
        """
        try:
            from vllm import LLM, SamplingParams
        except ImportError:
            raise ImportError("vLLM not installed. Install with: pip install vllm")
        
        self.model_path = model_path
        self.llm = None
        self.sampling_params = None
        self._init_llm(**kwargs)
    
    def _init_llm(self, **kwargs):
        """Initialize LLM with optimal settings"""
        try:
            from vllm import LLM
        except ImportError:
            raise ImportError("vLLM not installed")
        
        # Merge user kwargs with defaults
        init_kwargs = {
            "gpu_memory_utilization": vllm_config.gpu_memory_utilization,
            "dtype": vllm_config.dtype,
            "max_model_len": vllm_config.max_model_len,
            "enforce_eager": False,  # Enable KV cache
            "trust_remote_code": True,
        }
        init_kwargs.update(kwargs)
        
        logger.info(f"🚀 Initializing vLLM Engine")
        logger.info(f"   Model: {self.model_path}")
        logger.info(f"   Device: {vllm_config.device}")
        logger.info(f"   GPU Memory: {vllm_config.gpu_memory}GB")
        logger.info(f"   GPU Utilization: {init_kwargs['gpu_memory_utilization']}")
        logger.info(f"   Data Type: {init_kwargs['dtype']}")
        
        try:
            self.llm = LLM(model=self.model_path, **init_kwargs)
            logger.info("✅ vLLM Engine initialized successfully!")
        except Exception as e:
            logger.error(f"Failed to initialize vLLM: {e}")
            raise
    
    def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        top_p: float = 0.9,
        max_tokens: int = 1024,
        **kwargs
    ) -> str:
        """
        Generate text from prompt
        
        Args:
            prompt: Input prompt
            temperature: Sampling temperature
            top_p: Top-p sampling
            max_tokens: Maximum tokens to generate
            **kwargs: Additional sampling parameters
        
        Returns:
            Generated text
        """
        try:
            from vllm import SamplingParams
        except ImportError:
            raise ImportError("vLLM not installed")
        
        # Create sampling parameters
        sampling_params = SamplingParams(
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
            **kwargs
        )
        
        # Generate
        try:
            outputs = self.llm.generate([prompt], sampling_params)
            return outputs[0].outputs[0].text
        except Exception as e:
            logger.error(f"Generation failed: {e}")
            raise
    
    def generate_batch(
        self,
        prompts: List[str],
        temperature: float = 0.7,
        top_p: float = 0.9,
        max_tokens: int = 1024,
        **kwargs
    ) -> List[str]:
        """
        Generate text for multiple prompts
        
        Args:
            prompts: List of prompts
            temperature: Sampling temperature
            top_p: Top-p sampling
            max_tokens: Maximum tokens to generate
            **kwargs: Additional sampling parameters
        
        Returns:
            List of generated texts
        """
        try:
            from vllm import SamplingParams
        except ImportError:
            raise ImportError("vLLM not installed")
        
        # Create sampling parameters
        sampling_params = SamplingParams(
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
            **kwargs
        )
        
        # Generate batch
        try:
            outputs = self.llm.generate(prompts, sampling_params)
            return [output.outputs[0].text for output in outputs]
        except Exception as e:
            logger.error(f"Batch generation failed: {e}")
            raise
    
    def get_token_ids(self, text: str) -> List[int]:
        """Get token IDs for text"""
        try:
            return self.llm.get_tokenizer().encode(text)
        except Exception as e:
            logger.error(f"Failed to get token IDs: {e}")
            raise
    
    def get_token_count(self, text: str) -> int:
        """Count tokens in text"""
        return len(self.get_token_ids(text))
    
    def shutdown(self):
        """Cleanup resources"""
        if self.llm:
            del self.llm
            logger.info("vLLM Engine shutdown")


# Singleton instance
_vllm_engine = None


def get_vllm_engine(model_path: str = None, **kwargs) -> DirectvLLMEngine:
    """
    Get or create vLLM engine (singleton)
    
    Args:
        model_path: Model path (required for first call)
        **kwargs: Additional init arguments
    
    Returns:
        DirectvLLMEngine instance
    """
    global _vllm_engine
    
    if _vllm_engine is None:
        if not model_path:
            raise ValueError("model_path required for first initialization")
        _vllm_engine = DirectvLLMEngine(model_path, **kwargs)
    
    return _vllm_engine
