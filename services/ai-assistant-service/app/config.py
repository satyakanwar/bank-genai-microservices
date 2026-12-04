"""All AI settings come from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _f(name: str, default: str) -> float:
    return float(os.getenv(name, default))


def _i(name: str, default: str) -> int:
    return int(os.getenv(name, default))


def _default_prompts_dir() -> str:
    here = Path(__file__).resolve()
    for candidate in (here.parents[1] / "prompts", here.parents[3] / "prompts"):
        if candidate.is_dir():
            return str(candidate)
    return "/app/prompts"


@dataclass
class Settings:
    # Azure OpenAI
    azure_endpoint: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_ENDPOINT", ""))
    azure_api_key: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_API_KEY", ""))
    azure_api_version: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_API_VERSION", ""))
    chat_deployment: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT", ""))
    embedding_deployment: str = field(default_factory=lambda: os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", ""))
    request_timeout: float = field(default_factory=lambda: _f("AZURE_OPENAI_TIMEOUT_SECONDS", "30"))
    max_retries: int = field(default_factory=lambda: _i("AZURE_OPENAI_MAX_RETRIES", "4"))
    backoff_base: float = field(default_factory=lambda: _f("AZURE_OPENAI_BACKOFF_BASE_SECONDS", "1.0"))
    # Pricing (USD per 1M tokens) -- take from the Azure pricing page for YOUR deployment; never guessed
    price_input_per_1m: float | None = field(default_factory=lambda: float(v) if (v := os.getenv("AZURE_OPENAI_PRICE_INPUT_PER_1M")) else None)
    price_output_per_1m: float | None = field(default_factory=lambda: float(v) if (v := os.getenv("AZURE_OPENAI_PRICE_OUTPUT_PER_1M")) else None)
    price_embedding_per_1m: float | None = field(default_factory=lambda: float(v) if (v := os.getenv("AZURE_OPENAI_PRICE_EMBEDDING_PER_1M")) else None)

    # Azure Blob (read side of ingestion)
    storage_connection_string: str = field(default_factory=lambda: os.getenv("AZURE_STORAGE_CONNECTION_STRING", ""))
    storage_container: str = field(default_factory=lambda: os.getenv("AZURE_STORAGE_CONTAINER", "bank-policies"))

    # Vector DB
    qdrant_url: str = field(default_factory=lambda: os.getenv("QDRANT_URL", "http://qdrant:6333"))
    qdrant_collection: str = field(default_factory=lambda: os.getenv("QDRANT_COLLECTION", "bank_policies"))

    # RAG
    chunk_size_tokens: int = field(default_factory=lambda: _i("CHUNK_SIZE_TOKENS", "600"))
    chunk_overlap_tokens: int = field(default_factory=lambda: _i("CHUNK_OVERLAP_TOKENS", "80"))
    top_k: int = field(default_factory=lambda: _i("TOP_K", "4"))
    similarity_threshold: float = field(default_factory=lambda: _f("SIMILARITY_THRESHOLD", "0.75"))
    max_context_tokens: int = field(default_factory=lambda: _i("MAX_CONTEXT_TOKENS", "3500"))
    embedding_batch_size: int = field(default_factory=lambda: _i("EMBEDDING_BATCH_SIZE", "16"))

    # Generation (policy Q&A uses low temperature for factual, repeatable answers)
    temperature: float = field(default_factory=lambda: _f("TEMPERATURE", "0.2"))
    top_p: float = field(default_factory=lambda: _f("TOP_P", "1.0"))
    max_output_tokens: int = field(default_factory=lambda: _i("MAX_OUTPUT_TOKENS", "500"))
    explain_temperature: float = field(default_factory=lambda: _f("EXPLAIN_TEMPERATURE", "0.3"))
    max_input_chars: int = field(default_factory=lambda: _i("MAX_INPUT_CHARS", "2000"))
    escalation_confidence: float = field(default_factory=lambda: _f("ESCALATION_CONFIDENCE_THRESHOLD", "0.5"))

    # Governance
    rate_limit_per_minute: int = field(default_factory=lambda: _i("AI_RATE_LIMIT_PER_MINUTE", "10"))
    prompts_dir: str = field(default_factory=lambda: os.getenv("PROMPTS_DIR", _default_prompts_dir()))

    # Other services
    account_service_url: str = field(default_factory=lambda: os.getenv("ACCOUNT_SERVICE_URL", "http://account-service:8000"))
    transaction_service_url: str = field(default_factory=lambda: os.getenv("TRANSACTION_SERVICE_URL", "http://transaction-service:8000"))
    document_service_url: str = field(default_factory=lambda: os.getenv("DOCUMENT_SERVICE_URL", "http://document-service:8000"))

    @property
    def azure_openai_configured(self) -> bool:
        vals = [self.azure_endpoint, self.azure_api_key, self.azure_api_version, self.chat_deployment,
                self.embedding_deployment]
        return all(vals) and not any("<" in v for v in vals)

    @property
    def blob_configured(self) -> bool:
        return bool(self.storage_connection_string) and "<" not in self.storage_connection_string


settings = Settings()
