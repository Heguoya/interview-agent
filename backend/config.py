"""
Configuration management for the Interview Agent.
Loads settings from environment variables and .env file.
"""

import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Optional

# Load .env file if present (dev convenience; Docker uses real env vars)
try:
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent / ".env"
    if _env_path.is_file():
        load_dotenv(_env_path, override=False)
except ImportError:
    pass


@dataclass
class DeepSeekConfig:
    api_key: str = ""
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"           # deepseek-chat | deepseek-reasoner
    temperature: float = 0.7
    max_tokens: int = 2048
    timeout: int = 60


@dataclass
class ModelConfig:
    llm_model: str = "deepseek-chat"
    llm_provider: str = "deepseek"            # deepseek | ollama | local (OpenAI-compatible)
    ollama_host: str = "http://localhost:11434"
    local_llm_base_url: str = "http://localhost:8000/v1"  # OpenAI-compatible local server
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_dim: int = 512
    embedding_device: str = "cpu"
    reranker_model: str = "BAAI/bge-reranker-large"


@dataclass
class VectorStoreConfig:
    backend: str = "pgvector"            # chromadb | redis | pgvector
    persist_dir: str = "./chroma_db"
    collection_name: str = "interview_knowledge"
    redis_url: str = "redis://127.0.0.1:6379"


@dataclass
class RAGConfig:
    repo_root: str = "./knowledge"        # override via REPO_ROOT env var
    chunk_size: int = 512
    chunk_overlap: int = 128
    top_k_retrieval: int = 5
    use_reranker: bool = False


@dataclass
class TTSConfig:
    provider: str = "edge-tts"            # edge-tts | qianwen
    voice: str = "zh-CN-XiaoxiaoNeural"
    rate: str = "+0%"
    # 通义千问 TTS
    qianwen_api_key: str = ""
    qianwen_model: str = "cosyvoice-v1"
    qianwen_voice: str = "longxiaochun"


@dataclass
class ASRConfig:
    provider: str = "dashscope"          # dashscope | whisper
    whisper_model: str = "tiny"
    dashscope_model: str = "paraformer-v2"
    llm_correction: bool = True          # 识别完成后是否用 LLM 做技术语境二次纠错（贴合技术）


_db_pw = os.getenv("POSTGRES_PASSWORD", "root")
_default_db_path = f"postgresql+asyncpg://postgres:{_db_pw}@localhost:5432/postgres"


@dataclass
class WeChatPayConfig:
    """微信支付 V3 配置。字段全部为空时视为未配置（走 mock 下单）。

    - mchid / appid / api_v3_key / serial_no / private_key 齐全 => enabled
    - notify_url 为支付成功回调地址（公网可访问）
    - platform_public_key 为微信平台证书公钥（回调验签用，可选项；
      未配置时本地/测试环境跳过验签，仅生产强校验）
    """
    mchid: str = ""
    appid: str = ""
    api_v3_key: str = ""
    serial_no: str = ""
    private_key: str = ""
    notify_url: str = ""
    platform_public_key: str = ""
    enabled: bool = False

    @classmethod
    def from_env(cls) -> "WeChatPayConfig":
        mchid = os.getenv("WXPAY_MCHID", "")
        appid = os.getenv("WXPAY_APPID", "")
        api_v3_key = os.getenv("WXPAY_API_V3_KEY", "")
        serial_no = os.getenv("WXPAY_SERIAL_NO", "")
        private_key = os.getenv("WXPAY_PRIVATE_KEY", "")
        notify_url = os.getenv("WXPAY_NOTIFY_URL", "")
        platform_public_key = os.getenv("WXPAY_PLATFORM_PUBLIC_KEY", "")
        enabled = all([mchid, appid, api_v3_key, serial_no, private_key])
        return cls(
            mchid=mchid, appid=appid, api_v3_key=api_v3_key,
            serial_no=serial_no, private_key=private_key,
            notify_url=notify_url, platform_public_key=platform_public_key,
            enabled=enabled,
        )


@dataclass
class AppConfig:
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False
    db_path: str = _default_db_path
    cors_allow_origins: str = "*"
    session_ttl_seconds: int = 3600  # 1 hour default


@dataclass
class Config:
    model: ModelConfig = field(default_factory=ModelConfig)
    deepseek: DeepSeekConfig = field(default_factory=DeepSeekConfig)
    vector_store: VectorStoreConfig = field(default_factory=VectorStoreConfig)
    rag: RAGConfig = field(default_factory=RAGConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    asr: ASRConfig = field(default_factory=ASRConfig)
    app: AppConfig = field(default_factory=AppConfig)
    wxpay: WeChatPayConfig = field(default_factory=WeChatPayConfig)

    @classmethod
    def from_env(cls) -> "Config":
        """Load configuration from environment variables."""
        config = cls()

        config.app.host = os.getenv("APP_HOST", "0.0.0.0")
        config.app.port = int(os.getenv("APP_PORT", "8000"))
        config.app.debug = os.getenv("APP_DEBUG", "false").lower() == "true"
        config.app.db_path = os.getenv("DB_PATH", config.app.db_path)
        config.app.cors_allow_origins = os.getenv("CORS_ALLOW_ORIGINS", config.app.cors_allow_origins)
        config.app.session_ttl_seconds = int(os.getenv("SESSION_TTL_SECONDS", str(config.app.session_ttl_seconds)))

        config.model.llm_model = os.getenv("LLM_MODEL", config.model.llm_model)
        config.model.llm_provider = os.getenv("LLM_PROVIDER", config.model.llm_provider)
        config.model.local_llm_base_url = os.getenv("LOCAL_LLM_BASE_URL", config.model.local_llm_base_url)
        config.model.ollama_host = os.getenv("OLLAMA_HOST", config.model.ollama_host)
        config.model.embedding_model = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")
        config.model.embedding_device = os.getenv("EMBEDDING_DEVICE", "cpu")

        # DeepSeek config
        config.deepseek.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        config.deepseek.base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        config.deepseek.model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        config.deepseek.temperature = float(os.getenv("DEEPSEEK_TEMPERATURE", "0.7"))
        config.deepseek.max_tokens = int(os.getenv("DEEPSEEK_MAX_TOKENS", "2048"))

        config.vector_store.backend = os.getenv("VECTOR_BACKEND", "pgvector")
        config.vector_store.persist_dir = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
        config.vector_store.redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379")

        config.rag.repo_root = os.getenv("REPO_ROOT", "./knowledge")
        config.tts.provider = os.getenv("TTS_PROVIDER", "edge-tts")
        config.tts.qianwen_api_key = os.getenv("DASHSCOPE_API_KEY", "")

        # 微信支付 V3 配置
        config.wxpay = WeChatPayConfig.from_env()

        # ASR configuration
        config.asr.provider = os.getenv("ASR_PROVIDER", "dashscope")
        config.asr.whisper_model = os.getenv("WHISPER_MODEL", config.asr.whisper_model)
        config.asr.llm_correction = os.getenv("ASR_LLM_CORRECTION", "true").lower() != "false"

        return config


config = Config.from_env()
