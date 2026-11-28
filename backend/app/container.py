"""Dependency container: built once in create_app(), stored on app.state.

Everything the handlers need (DB sessions, vector store, models, limiter) hangs off this object,
which is why tests can build an app with fakes and no global state.
"""
import asyncio
from dataclasses import dataclass

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .ratelimit import RateLimiter
from .services.embeddings import Embedder
from .services.ingestion import Ingestor
from .services.llm import LLM
from .services.rag import RagService
from .services.vectorstore import VectorStore


def make_session_factory(url: str) -> sessionmaker[Session]:
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")      # readers don't block the writer
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")       # SQLite ignores FKs unless asked
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()
    return sessionmaker(engine, expire_on_commit=False)


@dataclass
class Container:
    settings: Settings
    session: sessionmaker
    vectors: VectorStore
    embedder: Embedder
    llm: LLM
    ingestor: Ingestor
    rag: RagService
    limiter: RateLimiter
    llm_sem: asyncio.Semaphore
