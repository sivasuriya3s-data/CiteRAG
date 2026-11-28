"""Application factory.  Run with:  uvicorn app.main:create_app --factory"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import select

from .config import Settings, get_settings
from .container import Container, make_session_factory
from .errors import install_error_handlers
from .logging_setup import setup_logging
from .middleware import RequestContextMiddleware
from .models import Base, User
from .ratelimit import RateLimiter
from .routers import admin, auth, chat, conversations, documents, system
from .security import hash_password
from .services.embeddings import Embedder, SentenceTransformerEmbedder
from .services.ingestion import Ingestor
from .services.llm import LLM, OllamaLLM
from .services.rag import RagService
from .services.vectorstore import VectorStore

log = logging.getLogger("app")


def create_app(settings: Settings | None = None, *, embedder: Embedder | None = None,
               llm: LLM | None = None) -> FastAPI:
    s = settings or get_settings()
    setup_logging(s.env)
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.upload_dir.mkdir(parents=True, exist_ok=True)

    sf = make_session_factory(s.db_url)
    embedder = embedder or SentenceTransformerEmbedder(s.embed_model)
    vectors = VectorStore(str(s.data_dir / "chroma"))
    llm = llm or OllamaLLM(s.ollama_host, s.llm_model, s.llm_timeout_s, s.llm_keep_alive, s.num_ctx)
    container = Container(
        settings=s, session=sf, vectors=vectors, embedder=embedder, llm=llm,
        ingestor=Ingestor(s, sf, embedder, vectors), rag=RagService(s, embedder, vectors),
        limiter=RateLimiter(), llm_sem=asyncio.Semaphore(s.llm_concurrency),
    )

    # Idempotent, so safe on every start. NOTE: add Alembic before the schema ever changes in prod.
    Base.metadata.create_all(sf.kw["bind"])
    _bootstrap_admin(container)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        n = container.ingestor.recover()
        if n:
            log.info("re-queued unfinished documents", extra={"count": n})
        warm = asyncio.create_task(_warmup(container)) if s.warmup else None
        log.info("started", extra={"env": s.env, "llm": s.llm_model, "embed": s.embed_model})
        yield
        if warm:
            warm.cancel()
        container.ingestor.shutdown()

    app = FastAPI(title="Document Q&A", version="1.0.0", lifespan=lifespan,
                  docs_url=None if s.env == "prod" else "/api/docs",
                  redoc_url=None, openapi_url=None if s.env == "prod" else "/api/openapi.json")
    app.state.c = container
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    for r in (system.router, auth.router, documents.router, conversations.router, chat.router, admin.router):
        app.include_router(r)
    return app


def _bootstrap_admin(c: Container) -> None:
    """Create the first admin from env if it doesn't exist yet (so a fresh deployment is usable)."""
    s = c.settings
    if not s.admin_password:
        return
    with c.session() as db:
        if db.scalar(select(User).where(User.email == s.admin_email.lower())):
            return
        db.add(User(email=s.admin_email.lower(), password_hash=hash_password(s.admin_password), role="admin"))
        db.commit()
        log.info("bootstrapped admin user", extra={"email": s.admin_email})


async def _warmup(c: Container) -> None:
    try:
        await asyncio.to_thread(c.embedder.embed, ["warmup"])
        await c.llm.warmup()
        log.info("models warmed up")
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 - warmup is best-effort
        log.warning("warmup failed (will load on first use)", extra={"error": repr(e)})
