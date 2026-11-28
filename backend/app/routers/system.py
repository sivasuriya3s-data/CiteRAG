"""Operational endpoints (not under /api, so nginx never exposes them to the internet).

/healthz  liveness  - "is the process up?"  Orchestrator restarts the container if this fails.
/readyz   readiness - "can it serve traffic?" Checks DB, vector store and the LLM.
/metrics  Prometheus scrape target.
"""
import asyncio

from fastapi import APIRouter, Depends, Response
from fastapi.concurrency import run_in_threadpool
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from ..container import Container
from ..deps import container
from ..schemas import PublicConfig

router = APIRouter(tags=["system"])


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(response: Response, c: Container = Depends(container)):
    def db_check():
        with c.session() as db:
            db.execute(text("SELECT 1"))
        return "ok"

    async def guarded(name, coro):
        try:
            return name, await asyncio.wait_for(coro, timeout=5)
        except Exception as e:  # noqa: BLE001
            return name, f"fail: {type(e).__name__}"

    llm_ok, llm_msg = await c.llm.health()
    results = dict(await asyncio.gather(
        guarded("database", run_in_threadpool(db_check)),
        guarded("vectorstore", run_in_threadpool(lambda: "ok" if c.vectors.count() >= 0 else "fail")),
    ))
    results["llm"] = llm_msg
    ready = all(v == "ok" for v in results.values()) and llm_ok
    response.status_code = 200 if ready else 503
    return {"status": "ready" if ready else "degraded", "checks": results}


@router.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/api/config", response_model=PublicConfig)
def public_config(c: Container = Depends(container)):
    s = c.settings
    return PublicConfig(max_upload_mb=s.max_upload_mb, max_question_chars=s.max_question_chars,
                        llm_model=s.llm_model, embed_model=s.embed_model)
