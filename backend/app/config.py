"""Centralized application settings, loaded from environment variables / .env.

Every setting has a safe default so the app can still import and boot (e.g.
for local frontend development or automated tests) without a fully
configured .env — real Atlas/LLM calls will simply fail clearly
at request time if left unconfigured, instead of crashing the whole server.
"""
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore",
                                      populate_by_name=True)

    # MongoDB Atlas
    # MONGODB_URL is accepted too, because the two names are easy to mix up.
    mongodb_uri: str = Field(
        default="mongodb://localhost:27017",
        validation_alias=AliasChoices("MONGODB_URI", "MONGODB_URL"),
    )
    mongodb_db_name: str = "conversational_data_analyst"

    # Language model: any OpenAI-compatible endpoint. The default is Ollama on this machine.
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = ""
    llm_models: str = "qwen2.5-coder:7b"  # comma-separated, tried in order
    llm_timeout_seconds: int = 120

    # Embeddings run in this process, so they need no key and have no quota.
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dimensions: int = 384

    # Collections / vector index
    vector_index_name: str = "schema_vector_index_384"
    vector_collection_name: str = "schema_vectors"
    uploads_collection_name: str = "uploads"
    chat_history_collection_name: str = "chat_history"

    # App
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_size_mb: int = 25
    environment: str = "development"

    @property
    def llm_model_list(self) -> list[str]:
        return [model.strip() for model in self.llm_models.split(",") if model.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
