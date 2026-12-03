import os
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).parent.parent
ENV_FILE_PATH = PROJECT_ROOT / ".env"


class BaseConfigSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        extra="ignore",
        frozen=True,
        env_nested_delimiter="__",
        case_sensitive=False,
    )


class ArxivSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="ARXIV__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    base_url: str = "https://export.arxiv.org/api/query"
    pdf_cache_dir: str = "./data/arxiv_pdfs"
    rate_limit_delay: float = 3.0
    timeout_seconds: int = 60
    max_results: int = 15
    search_category: str = "cs.AI"
    # Optional full arXiv query. When set, overrides search_category.
    # Example population-synthesis query:
    # (all:"iterative proportional fitting" OR all:"synthetic population" OR all:microsimulation OR all:"population synthesis")
    search_query: Optional[str] = None
    # Niche playbooks for the daily Airflow DAG (comma-separated; empty disables niches).
    # Env: ARXIV__DAILY_DOMAIN_PLAYBOOKS=synthetic-population,knowledge-graphs,graph-traversal
    daily_domain_playbooks: str = (
        "synthetic-population,knowledge-graphs,graph-traversal"
    )
    download_max_retries: int = 3
    download_retry_delay_base: float = 5.0
    max_concurrent_downloads: int = 5
    max_concurrent_parsing: int = 1

    namespaces: dict = {
        "atom": "http://www.w3.org/2005/Atom",
        "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
        "arxiv": "http://arxiv.org/schemas/atom",
    }

    @field_validator("pdf_cache_dir")
    @classmethod
    def validate_cache_dir(cls, v: str) -> str:
        os.makedirs(v, exist_ok=True)
        return v

    def daily_domain_playbook_ids(self) -> List[str]:
        """Parsed niche playbook ids for the daily DAG (empty = niches off)."""
        from src.services.arxiv.domains import parse_domain_playbooks

        return parse_domain_playbooks(self.daily_domain_playbooks)


class PDFParserSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="PDF_PARSER__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    # Operational sources (IRS publications and the like) run past 30 pages and
    # the parser drops the whole PDF when it hits the ceiling.
    max_pages: int = 50
    max_file_size_mb: int = 20
    do_ocr: bool = False
    do_table_structure: bool = True


class ChunkingSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="CHUNKING__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    chunk_size: int = 600  # Target words per chunk
    overlap_size: int = 100  # Words to overlap between chunks
    min_chunk_size: int = 100  # Minimum words for a valid chunk
    section_based: bool = True  # Use section-based chunking when available


class OpenSearchSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="OPENSEARCH__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    host: str = "http://localhost:9200"
    index_name: str = "arxiv-papers"
    chunk_index_suffix: str = "chunks"  # Creates single hybrid index: {index_name}-{suffix}
    max_text_size: int = 1000000

    # Vector search settings
    vector_dimension: int = 1024  # Jina embeddings dimension
    vector_space_type: str = "cosinesimil"  # cosinesimil, l2, innerproduct

    # Hybrid search settings
    rrf_pipeline_name: str = "hybrid-rrf-pipeline"
    hybrid_search_size_multiplier: int = 2  # Get k*multiplier for better recall


class LangfuseSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="LANGFUSE__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    public_key: str = ""
    secret_key: str = ""
    host: str = "http://localhost:3000"  # Self-hosted Langfuse URL
    enabled: bool = True
    flush_at: int = 15  # Number of events before flushing
    flush_interval: float = 1.0  # Seconds between flushes
    max_retries: int = 3
    timeout: int = 30
    debug: bool = False


class RedisSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="REDIS__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    host: str = "localhost"
    port: int = 6379
    password: str = ""
    db: int = 0
    decode_responses: bool = True
    socket_timeout: int = 30
    socket_connect_timeout: int = 30

    # Cache settings
    ttl_hours: int = 6  # Cache TTL in hours


class TelegramSettings(BaseConfigSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="TELEGRAM__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    bot_token: str = ""
    enabled: bool = False


class DGXSettings(BaseConfigSettings):
    """Connection to the DGX inference node (OpenAI-compatible API).

    The DGX exposes an OpenAI-compatible surface at an ``/v1`` base URL and
    authenticates with a bearer token, so every serving stack behind it (SGLang,
    vLLM, Ollama) is reached the same way -- only ``api_url`` and ``model`` change.

    Leaving ``api_url`` empty disables the backend: the app then behaves exactly
    as before and serves every request from the local Ollama host.
    """

    model_config = SettingsConfigDict(
        env_file=[".env", str(ENV_FILE_PATH)],
        env_prefix="DGX__",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    # OpenAI-compatible base URL, e.g. https://dgx.skymantics.net/v1
    api_url: str = ""
    # Bearer token for the endpoint (leave empty if the endpoint is open)
    api_key: str = ""
    # Model id served by the DGX, e.g. deepseek-v4.1-flash
    model: str = ""
    timeout: int = 300
    # Reasoning models spend this budget on reasoning before writing any text.
    max_tokens: int = 8192
    # Sent as reasoning_effort. Long reasoning is slow enough to hit a proxy
    # timeout, so keep it low; leave blank to use the model's own default.
    reasoning_effort: Optional[Literal["low", "medium", "high"]] = "low"
    # Context window, sent as options.num_ctx. An Ollama stack honours it;
    # SGLang and vLLM ignore it. Leave unset to use whatever the endpoint defaults to.
    num_ctx: Optional[int] = None
    # How ChatOpenAI should coerce structured output. SGLang and vLLM
    # implement json_schema via constrained decoding, which needs no tool-call server flags.
    structured_output_method: Literal["json_schema", "json_mode", "function_calling"] = "json_schema"

    @property
    def configured(self) -> bool:
        """True when enough is set to route requests to the DGX."""
        return bool(self.api_url.strip())

    @field_validator("api_url")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @field_validator("num_ctx", "reasoning_effort", mode="before")
    @classmethod
    def blank_is_unset(cls, v):
        """Treat a blank variable such as ``DGX__NUM_CTX=`` as unset."""
        if isinstance(v, str) and not v.strip():
            return None
        return v


class Settings(BaseConfigSettings):
    app_version: str = "0.1.0"
    debug: bool = True
    environment: Literal["development", "staging", "production"] = "development"
    service_name: str = "ara-api"

    postgres_database_url: str = "postgresql://rag_user:rag_password@localhost:5432/rag_db"
    postgres_echo_sql: bool = False
    postgres_pool_size: int = 20
    postgres_max_overflow: int = 0

    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:1b"
    ollama_timeout: int = 300

    # Backend used when a request does not ask for one. Keep "ollama" so the
    # default deployment is unchanged; set LLM_BACKEND=dgx to flip it.
    llm_backend: Literal["ollama", "dgx"] = "ollama"

    # Jina AI embeddings configuration
    jina_api_key: str = ""

    arxiv: ArxivSettings = Field(default_factory=ArxivSettings)
    pdf_parser: PDFParserSettings = Field(default_factory=PDFParserSettings)
    chunking: ChunkingSettings = Field(default_factory=ChunkingSettings)
    opensearch: OpenSearchSettings = Field(default_factory=OpenSearchSettings)
    langfuse: LangfuseSettings = Field(default_factory=LangfuseSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    telegram: TelegramSettings = Field(default_factory=TelegramSettings)
    dgx: DGXSettings = Field(default_factory=DGXSettings)

    @field_validator("postgres_database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not (v.startswith("postgresql://") or v.startswith("postgresql+psycopg2://")):
            raise ValueError("Database URL must start with 'postgresql://' or 'postgresql+psycopg2://'")
        return v


def get_settings() -> Settings:
    return Settings()
