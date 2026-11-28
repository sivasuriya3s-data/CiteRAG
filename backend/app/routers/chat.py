"""POST /api/chat/stream  ->  Server-Sent Events.

Event sequence:  meta -> sources -> token* -> done        (or `error` at any point)
Comment lines (": ping") are heartbeats so proxies don't close the connection while the model loads.

Design notes
- Retrieval and DB work are blocking, so they run in a threadpool; the event loop only moves bytes.
- The LLM is guarded by a semaphore: a CPU model can serve one answer at a time; others queue (with a timeout).
- If the client disconnects mid-answer, we still persist what was generated (status="cancelled").
"""
import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..container import Container
from ..deps import audit, container, current_user
from ..errors import ApiError
from ..metrics import CHAT_LATENCY, CHAT_TOTAL, LLM_TOKENS
from ..models import Conversation, Message, User, now
from ..schemas import ChatIn
from ..services.llm import Token, Usage
from ..services.rag import REFUSAL

log = logging.getLogger("app.chat")
router = APIRouter(prefix="/api/chat", tags=["chat"])

_END = object()
HEARTBEAT = object()


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _next(it):
    try:
        return await it.__anext__()
    except StopAsyncIteration:
        return _END


async def with_heartbeat(source: AsyncIterator, interval: float) -> AsyncIterator:
    """Yield items from `source`, and HEARTBEAT whenever `interval` seconds pass with nothing new."""
    it = source.__aiter__()
    pending = asyncio.ensure_future(_next(it))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield HEARTBEAT
                continue
            item = pending.result()
            if item is _END:
                return
            yield item
            pending = asyncio.ensure_future(_next(it))
    finally:
        if not pending.done():
            pending.cancel()


@dataclass
class Prepared:
    conversation_id: str
    title: str
    is_new: bool
    question: str
    history: list[tuple[str, str]]
    doc_ids: list[str] | None = None


def _prepare(c: Container, user_id: str, body: ChatIn) -> Prepared:
    question = body.question.strip()
    if not question:
        raise ApiError(422, "validation_error", "Question must not be empty.")
    if len(question) > c.settings.max_question_chars:
        raise ApiError(422, "validation_error", f"Question exceeds {c.settings.max_question_chars} characters.")
    with c.session() as db:
        is_new = body.conversation_id is None
        if is_new:
            conv = Conversation(owner_id=user_id, title=(question[:60] + ("…" if len(question) > 60 else "")))
            db.add(conv)
            db.flush()
            history: list[tuple[str, str]] = []
        else:
            conv = db.get(Conversation, body.conversation_id)
            if not conv or conv.owner_id != user_id:
                raise ApiError(404, "not_found", "Conversation not found.")
            prev = db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.status == "complete")
                              .order_by(Message.id.desc()).limit(2 * c.settings.history_turns)).all()
            history = [(m.role, m.content) for m in reversed(prev)]
        db.add(Message(conversation_id=conv.id, role="user", content=question))
        conv.updated_at = now()
        db.commit()
        return Prepared(conv.id, conv.title, is_new, question, history, body.doc_ids or None)


def _persist(c: Container, p: Prepared, user_id: str, content: str, sources: list[dict], refused: bool,
             status: str, latency_ms: int, usage: Usage | None) -> int | None:
    with c.session() as db:
        conv = db.get(Conversation, p.conversation_id)
        if not conv:                                  # user deleted the conversation mid-stream
            return None
        msg = Message(conversation_id=conv.id, role="assistant", content=content, sources=sources, refused=refused,
                      status=status, latency_ms=latency_ms,
                      prompt_tokens=usage.prompt_tokens if usage else None,
                      completion_tokens=usage.completion_tokens if usage else None)
        db.add(msg)
        conv.updated_at = now()
        db.commit()
        return msg.id


async def _events(c: Container, p: Prepared, user_id: str) -> AsyncIterator[str]:
    t0 = time.perf_counter()
    parts: list[str] = []
    sources: list[dict] = []
    usage: Usage | None = None
    refused, outcome, saved = False, "error", False

    def ms() -> int:
        return int((time.perf_counter() - t0) * 1000)

    try:
        yield sse("meta", {"conversation_id": p.conversation_id, "title": p.title, "is_new": p.is_new})

        hits = await run_in_threadpool(c.rag.retrieve, p.question, user_id, p.doc_ids)
        refused = c.rag.should_refuse(hits)
        sources = [] if refused else [
            {"n": i, "doc_id": h.doc_id, "filename": h.filename, "page": h.page,
             "distance": round(h.distance, 4), "snippet": h.text[:600]} for i, h in enumerate(hits, 1)]
        yield sse("sources", {"sources": sources})

        if refused:
            parts.append(REFUSAL)
            yield sse("token", {"text": REFUSAL})
            outcome = "refused"
        else:
            try:
                await asyncio.wait_for(c.llm_sem.acquire(), timeout=c.settings.queue_timeout_s)
            except asyncio.TimeoutError:
                outcome = "busy"
                yield sse("error", {"code": "busy", "message": "The assistant is busy. Please try again shortly."})
                return
            try:
                messages = c.rag.build_messages(p.question, hits, p.history)
                async for ev in with_heartbeat(c.llm.stream(messages), interval=10):
                    if ev is HEARTBEAT:
                        yield ": ping\n\n"
                    elif isinstance(ev, Token):
                        parts.append(ev.text)
                        yield sse("token", {"text": ev.text})
                    elif isinstance(ev, Usage):
                        usage = ev
                        LLM_TOKENS.labels("prompt").inc(ev.prompt_tokens)
                        LLM_TOKENS.labels("completion").inc(ev.completion_tokens)
            finally:
                c.llm_sem.release()
            outcome = "answered"

        content = "".join(parts)
        msg_id = await run_in_threadpool(_persist, c, p, user_id, content, sources, refused, "complete", ms(), usage)
        saved = True
        await run_in_threadpool(audit, c, user_id, "chat", None, conversation_id=p.conversation_id,
                                doc_ids=sorted({s["doc_id"] for s in sources}), refused=refused,
                                question_chars=len(p.question))
        yield sse("done", {"message_id": msg_id, "refused": refused, "latency_ms": ms(),
                           "usage": usage.__dict__ if usage else None})

    except (asyncio.CancelledError, GeneratorExit):
        outcome = "cancelled"                        # client went away: keep the partial answer, then re-raise
        if not saved and parts:
            _persist(c, p, user_id, "".join(parts), sources, refused, "cancelled", ms(), usage)
            saved = True
        raise
    except Exception:
        log.exception("chat stream failed", extra={"conversation_id": p.conversation_id})
        outcome = "error"
        if not saved:
            await run_in_threadpool(_persist, c, p, user_id, "".join(parts), sources, refused, "error", ms(), usage)
            saved = True
        yield sse("error", {"code": "internal_error",
                            "message": "The answer could not be completed. Please try again."})
    finally:
        CHAT_TOTAL.labels(outcome).inc()
        CHAT_LATENCY.labels(outcome).observe(time.perf_counter() - t0)


@router.post("/stream")
async def stream(body: ChatIn, user: User = Depends(current_user), c: Container = Depends(container)):
    c.limiter.check(f"chat:{user.id}", c.settings.chat_rate_per_min)
    prepared = await run_in_threadpool(_prepare, c, user.id, body)     # errors here are normal JSON errors
    return StreamingResponse(_events(c, prepared, user.id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
