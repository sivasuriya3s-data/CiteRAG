"""All configuration comes from environment variables (prefix RAG_), validated at startup.

Twelve-factor rule: the same image runs in dev and prod; only the environment changes.
A misconfigured production deployment must FAIL FAST at boot, not run insecurely.
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-insecure-secret-do-not-use-in-production!!"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RAG_", env_file=".env", extra="ignore")

    env: Literal["dev", "prod", "test"] = "dev"
    data_dir: Path = Path("./data")
    database_url: str | None = None          # default: SQLite file in data_dir

    # --- auth / security
    jwt_secret: str = DEV_SECRET
    session_minutes: int = 480
    cookie_secure: bool = False              # True when served over HTTPS
    trust_proxy: bool = False                # read client IP from X-Real-IP (only behind our nginx)
    admin_email: str = "admin@example.com"
    admin_password: str | None = None

    # --- models
    embed_model: str = "BAAI/bge-small-en-v1.5"
    llm_model: str = "llama3.2:3b"
    ollama_host: str = "http://localhost:11434"
    llm_keep_alive: str = "30m"              # keep the model in RAM; reloading it costs ~2 minutes on CPU
    num_ctx: int = 4096
    warmup: bool = True

    # --- retrieval
    chunk_size: int = 200
    chunk_overlap: int = 40
    top_k: int = 4
    max_distance: float = 0.55               # cosine distance above which we refuse to answer
    history_turns: int = 3

    # --- limits
    max_upload_mb: int = 25
    max_pages: int = 500
    max_docs_per_user: int = 50
    max_question_chars: int = 2000
    chat_rate_per_min: int = 20
    upload_rate_per_min: int = 20
    login_rate_per_min: int = 10
    llm_concurrency: int = 1                 # a CPU model serves one answer at a time
    queue_timeout_s: float = 90              # how long a request may wait for the LLM
    llm_timeout_s: float = 600

    ingest_sync: bool = False                # tests only: ingest inline instead of in a worker thread

    @model_validator(mode="after")
    def _check(self):
        if self.env == "prod":
            if self.jwt_secret == DEV_SECRET or len(self.jwt_secret) < 32:
                raise ValueError("RAG_JWT_SECRET must be set to a random string of >= 32 chars in prod")
            if not self.admin_password or len(self.admin_password) < 12:
                raise ValueError("RAG_ADMIN_PASSWORD (>= 12 chars) is required in prod")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir / 'app.db'}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
