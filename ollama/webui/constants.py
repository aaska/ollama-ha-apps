"""Named constants and fallback catalog for the Ollama Ingress Model Manager."""

INGRESS_HOST = "0.0.0.0"
INGRESS_PORT = 8099
LOCAL_ALLOWED_IPS = frozenset({"127.0.0.1", "::1", "172.30.32.2"})

OLLAMA_API_BASE = "http://127.0.0.1:11434"
OLLAMA_SEARCH_URL = "https://ollama.com/search?o=popular"
USER_AGENT = "Ollama-HA-Addon/0.3 (+https://github.com/ollama/ollama)"

HTTP_TIMEOUT_SECONDS = 8
PULL_TIMEOUT_SECONDS = 7200
CATALOG_CACHE_TTL_SECONDS = 900

BYTES_PER_GB = 1024 ** 3
BYTES_PER_MB = 1024 ** 2

# Default Q4_K_M quantization memory estimate: ~0.70 GB per 1B parameters + runtime KV/context overhead
MEMORY_PER_BILLION_PARAMS_GB = 0.70
BASE_RUNTIME_OVERHEAD_GB = 0.80
DEFAULT_UNKNOWN_MODEL_GB = 4.80
EMBEDDING_DEFAULT_RAM_GB = 0.60

SAFE_MEMORY_RATIO = 0.78
TIGHT_MEMORY_RATIO = 0.95

COMPAT_FITS = "fits"
COMPAT_TIGHT = "tight"
COMPAT_TOO_LARGE = "too_large"

COMPAT_SORT_RANK = {
    COMPAT_FITS: 0,
    COMPAT_TIGHT: 1,
    COMPAT_TOO_LARGE: 2,
}

MODEL_NAME_REGEX = r"^[a-zA-Z0-9._-]+(?::[a-zA-Z0-9._-]+)?$"
PARAM_SIZE_REGEX = r"^(?:e)?(\d+(?:\.\d+)?)([bm])$"
MULTIPLIER_SUFFIXES = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}

# Offline / fallback popular models catalog from ollama.com/library
FALLBACK_MODELS = (
    {
        "name": "llama3.1",
        "description": "Meta Llama 3.1 multilingual large language models with tool calling support.",
        "pulls_text": "105M",
        "pulls_count": 105_000_000,
        "sizes": ["8b", "70b"],
        "capabilities": ["tools"],
    },
    {
        "name": "llama3.2",
        "description": "Compact Meta Llama 3.2 models optimized for edge and home server hardware.",
        "pulls_text": "78M",
        "pulls_count": 78_000_000,
        "sizes": ["1b", "3b"],
        "capabilities": ["tools"],
    },
    {
        "name": "deepseek-r1",
        "description": "Open reasoning models distilled across compact and large parameter scales.",
        "pulls_text": "64M",
        "pulls_count": 64_000_000,
        "sizes": ["1.5b", "7b", "8b", "14b", "32b", "70b"],
        "capabilities": ["thinking"],
    },
    {
        "name": "nomic-embed-text",
        "description": "High-performing open embedding model with a large token context window.",
        "pulls_text": "52M",
        "pulls_count": 52_000_000,
        "sizes": ["latest"],
        "capabilities": ["embedding"],
    },
    {
        "name": "qwen2.5",
        "description": "Alibaba Qwen 2.5 instruction-tuned models spanning 0.5B to 72B parameters.",
        "pulls_text": "46M",
        "pulls_count": 46_000_000,
        "sizes": ["0.5b", "1.5b", "3b", "7b", "14b", "32b", "72b"],
        "capabilities": ["tools"],
    },
    {
        "name": "mistral",
        "description": "Mistral AI 7B general-purpose model for fast local assistants and tool use.",
        "pulls_text": "41M",
        "pulls_count": 41_000_000,
        "sizes": ["7b"],
        "capabilities": ["tools"],
    },
    {
        "name": "gemma3",
        "description": "Google Gemma 3 multimodal and lightweight models built for single-device inference.",
        "pulls_text": "33M",
        "pulls_count": 33_000_000,
        "sizes": ["1b", "4b", "12b", "27b"],
        "capabilities": ["vision"],
    },
    {
        "name": "qwen3",
        "description": "Generation 3 Qwen hybrid reasoning and assistant models with tool support.",
        "pulls_text": "29M",
        "pulls_count": 29_000_000,
        "sizes": ["0.6b", "1.7b", "4b", "8b", "14b", "30b", "32b"],
        "capabilities": ["tools", "thinking"],
    },
    {
        "name": "phi4-mini",
        "description": "Microsoft compact Phi-4 Mini model tuned for strong reasoning in low memory.",
        "pulls_text": "16M",
        "pulls_count": 16_000_000,
        "sizes": ["3.8b"],
        "capabilities": ["tools"],
    },
    {
        "name": "qwen2.5-coder",
        "description": "Code-specialized Qwen 2.5 models for scripting, YAML, and automation tasks.",
        "pulls_text": "15M",
        "pulls_count": 15_000_000,
        "sizes": ["0.5b", "1.5b", "3b", "7b", "14b", "32b"],
        "capabilities": ["tools"],
    },
    {
        "name": "mxbai-embed-large",
        "description": "State-of-the-art sentence and document embedding model from Mixedbread AI.",
        "pulls_text": "12M",
        "pulls_count": 12_000_000,
        "sizes": ["335m"],
        "capabilities": ["embedding"],
    },
    {
        "name": "smollm2",
        "description": "Ultra-lightweight Hugging Face SmolLM2 models ideal for Raspberry Pi and low-RAM hosts.",
        "pulls_text": "9.5M",
        "pulls_count": 9_500_000,
        "sizes": ["135m", "360m", "1.7b"],
        "capabilities": ["tools"],
    },
    {
        "name": "llama3.3",
        "description": "High-capacity Meta Llama 3.3 70B instruction model for workstation-class systems.",
        "pulls_text": "8.8M",
        "pulls_count": 8_800_000,
        "sizes": ["70b"],
        "capabilities": ["tools"],
    },
)
