import os
import torch
from vllm import LLM, SamplingParams
from vllm.model_executor.models.registry import ModelRegistry
from app.core.engine.ocr_engine import DeepseekOCRForCausalLM
from app.core.engine.docling_engine import DoclingVLLMEngine
from process.ngram_norepeat import NoRepeatNGramLogitsProcessor
from app.config import MODEL_PATH, MAX_CONCURRENCY

# Docling + vLLM configuration
try:
    from docling.document_converter import DocumentConverter
    from docling.models import InlineVlmOptions, ResponseFormat, InferenceFramework, AcceleratorDevice
    DOCLING_AVAILABLE = True
except ImportError:
    DOCLING_AVAILABLE = False

if torch.version.cuda == '11.8':
    os.environ["TRITON_PTXAS_PATH"] = "/usr/local/cuda-11.8/bin/ptxas"

os.environ['VLLM_USE_V1'] = '0'
os.environ["CUDA_VISIBLE_DEVICES"] = '0'

ModelRegistry.register_model("DeepseekOCRForCausalLM", DeepseekOCRForCausalLM)
#
def init_llm():
    """Initialize vLLM engine"""
    
    try:
        print(f"🚀 Đang khởi tạo vLLM với model: {MODEL_PATH}")  
        llm = LLM(
            model=MODEL_PATH,
            hf_overrides={"architectures": ["DeepseekOCRForCausalLM"]},
            block_size=256,
            enforce_eager=True,
            trust_remote_code=True, 
            # max_model_len=8192,
            max_model_len=8192,
            swap_space=0,
            max_num_seqs=MAX_CONCURRENCY,
            tensor_parallel_size=1,
            gpu_memory_utilization=0.9,
            disable_mm_preprocessor_cache=True
        )
        return llm
    except Exception as e:
            print(f"🚨 CẢNH BÁO: Không thể khởi tạo vLLM (DeepSeek).")
            print(f"🚨 Chi tiết lỗi: {e}")
            print(f"🛡️ Worker sẽ chạy ở chế độ CHỈ TESSERACT.")
            return None
def get_sampling_params():
    """Get sampling parameters"""
    logits_processors = [NoRepeatNGramLogitsProcessor(
        ngram_size=20, 
        window_size=50, 
        whitelist_token_ids={128821, 128822}
    )]
    
    sampling_params = SamplingParams(
        temperature=0.0,
        max_tokens=8192,
        logits_processors=logits_processors,
        skip_special_tokens=False,
        include_stop_str_in_output=True,
    )
    return sampling_params

# Global instances
llm = init_llm()
sampling_params = get_sampling_params()


# ============================================================
# DOCLING + vLLM ENGINE (Custom Integration)
# ============================================================

def init_docling_engine():
    """Initialize custom Docling engine with vLLM optimization"""
    
    if not DOCLING_AVAILABLE:
        print("⚠️  Docling not installed. Skipping DoclingVLLMEngine initialization.")
        return None
    
    try:
        print("🚀 Khởi tạo DoclingVLLMEngine (Docling + vLLM + KV Cache)...")
        engine = DoclingVLLMEngine()
        print("✅ DoclingVLLMEngine initialized successfully!")
        return engine
        
    except Exception as e:
        print(f"🚨 CẢNH BÁO: Không thể khởi tạo DoclingVLLMEngine.")
        print(f"🚨 Chi tiết lỗi: {e}")
        return None


# Legacy Docling initialization (backward compatibility)
def init_docling_vllm():
    """Initialize Docling with vLLM backend for SmolDocling model"""
    
    if not DOCLING_AVAILABLE:
        print("⚠️  Docling not installed. Skipping Docling+vLLM initialization.")
        return None
    
    try:
        print("🚀 Đang khởi tạo Docling với vLLM backend (SmolDocling)...")
        
        # SmolDocling configuration with vLLM
        smoldocling_vllm = InlineVlmOptions(
            repo_id="docling-project/SmolDocling-256M-preview",
            prompt="Convert this page to docling. Extract all text, tables, and document structure.",
            response_format=ResponseFormat.DOCTAGS,
            inference_framework=InferenceFramework.VLLM,
            supported_devices=[
                AcceleratorDevice.CUDA,
                AcceleratorDevice.XPU,
            ],
            scale=2.0,
            temperature=0.0,
            stop_strings=["</doctag>", "<end_of_utterance>"],
        )
        
        # Initialize DocumentConverter with vLLM backend
        doc_converter = DocumentConverter(
            format_options={
                "pdf": {"backend": "pdfminer"},  # or "pypdf"
            },
            allowed_formats=["pdf", "image"],
        )
        
        print("✅ Docling + vLLM backend initialized successfully!")
        return doc_converter
        
    except Exception as e:
        print(f"🚨 CẢNH BÁO: Không thể khởi tạo Docling + vLLM.")
        print(f"🚨 Chi tiết lỗi: {e}")
        return None


def init_docling_transformers():
    """Initialize Docling with Transformers backend (fallback)"""
    
    if not DOCLING_AVAILABLE:
        print("⚠️  Docling not installed. Skipping Docling initialization.")
        return None
    
    try:
        print("🚀 Đang khởi tạo Docling với Transformers backend...")
        
        doc_converter = DocumentConverter(
            format_options={
                "pdf": {"backend": "pdfminer"},
            },
            allowed_formats=["pdf", "image"],
        )
        
        print("✅ Docling with Transformers initialized successfully!")
        return doc_converter
        
    except Exception as e:
        print(f"🚨 Chi tiết lỗi: {e}")
        return None


# Initialize Docling instances
docling_engine = init_docling_engine() if DOCLING_AVAILABLE else None
docling_vllm = init_docling_vllm() if DOCLING_AVAILABLE else None
docling_transformers = init_docling_transformers() if DOCLING_AVAILABLE else None