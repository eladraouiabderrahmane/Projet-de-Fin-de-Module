"""Configuration lue dans les variables d'environnement (et le fichier .env en local)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Base de données (en local : conteneur exposé sur le port 5433)
    postgres_user: str = "support"
    postgres_password: str = "support"
    postgres_db: str = "support"
    postgres_host: str = "localhost"
    postgres_port: int = 5433
    database_url: str | None = None  # prioritaire si défini (cas du conteneur api)

    # LLM local (Ollama) pour la reformulation des réponses
    llm_enabled: bool = True
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    # au-delà, la réponse factuelle part sans reformulation (objectif p95 < 8 s)
    llm_timeout_s: float = 6.0

    # ChromaDB (base de connaissances des agents RAG) et modèle d'embeddings (Ollama, multilingue)
    chroma_url: str = "http://localhost:8001"
    embedding_model: str = "bge-m3"

    # Langfuse (traçage) : désactivé si les clés sont absentes
    langfuse_public_key: str | None = "pk-lf-local-dev"
    langfuse_secret_key: str | None = "sk-lf-local-dev"
    langfuse_base_url: str = "http://localhost:3000"  # adresse utilisée par l'API pour envoyer les traces
    langfuse_ui_url: str = "http://localhost:3000"    # adresse des liens affichés (navigateur)

    @property
    def dsn(self) -> str:
        return self.database_url or (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
