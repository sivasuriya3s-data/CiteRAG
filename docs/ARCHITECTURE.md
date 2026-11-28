# Document Q&A: how it works and why it's built this way

## 1. The request path

```
Browser ──► nginx (web) ──► FastAPI (backend) ──► Ollama (LLM)
  React UI    /api/* proxy      auth · RAG · jobs      llama3.2:3b
              static files      SQLite · Chroma · files
```

| Layer | Job | Where |
|---|---|---|
| UI | Login, upload, streaming chat, citations | `frontend/src` |
| Gateway | Serves the UI, proxies `/api`, security headers, no response buffering for streaming | `frontend/nginx` |
| API | Auth, per-user data, RAG pipeline, background ingestion, metrics | `backend/app` |
| Models | Embeddings run in the API process; the LLM is a separate container | `services/embeddings.py`, `services/llm.py` |

Only nginx is published (port 8501). The backend and Ollama are unreachable from outside the compose network.

## 2. The RAG pipeline (the same idea as the Streamlit prototype, now production-shaped)

**Ingestion** (background worker, `services/ingestion.py`): PDF → text per page → overlapping word chunks → embeddings → Chroma.
Every chunk is stored with `{doc_id, owner_id, filename, page}`; the page number is what makes a citation possible.

**Query** (`routers/chat.py` + `services/rag.py`):

1. Embed the question with the *same* model used for the chunks.
2. Ask Chroma for the nearest chunks **filtered by `owner_id`**.
3. **Refuse before generating**: if the best chunk's cosine distance is above `RAG_MAX_DISTANCE` (0.55), answer "I don't know" without calling the LLM. Free, instant, and it cannot hallucinate.
4. Otherwise build a prompt: system rules + recent history + numbered passages inside `<context>` tags + the question.
5. Stream tokens to the browser. The model cites `[1]`, `[2]`; the UI turns those into chips that open the matching source card (snippet, page, "open the PDF at that page").

Citations are trustworthy because the *sources list comes from retrieval metadata*, not from the model's text. A made-up `[9]` is left as plain text, never a chip.

## 3. Production concerns and where each one lives

| Concern | Decision | File |
|---|---|---|
| **Config** | All env vars, validated at boot. Prod refuses to start with the dev secret or no admin password. | `config.py` |
| **Authentication** | Scrypt password hashes; JWT in an **httpOnly, SameSite=Strict** cookie so JavaScript (and any XSS) can't read it. | `security.py`, `routers/auth.py` |
| **CSRF** | State-changing requests authenticated by cookie must carry `X-Requested-With: fetch`. Browsers can't add that header cross-site without a CORS preflight, which we never allow. | `deps.py` |
| **User enumeration** | Same error + same timing for wrong password vs unknown email. | `routers/auth.py` |
| **Data isolation** | Every DB query is scoped by owner; every vector query filters on `owner_id`; foreign IDs return 404, not 403. Tested with two users. | `routers/*`, `vectorstore.py`, `tests/test_api.py` |
| **Upload safety** | Streamed to disk with a size cap, magic-byte check (`%PDF-`), sanitized filename, SHA-256 dedupe, per-user quota, page limit. | `routers/documents.py` |
| **Long work off the request path** | Upload returns `202`; a worker indexes; the UI polls status. Unfinished jobs are re-queued after a crash. | `services/ingestion.py` |
| **Streaming** | Server-Sent Events with heartbeats so proxies don't cut the connection while the model loads. | `routers/chat.py` |
| **Backpressure** | A semaphore limits concurrent LLM calls (CPU = one at a time); waiters time out with a clear "busy" error. | `routers/chat.py` |
| **Client disconnects** | Stop button aborts the stream; the partial answer is saved with `status=cancelled`. | `routers/chat.py`, `hooks.tsx` |
| **Rate limiting** | Sliding window per user (chat, upload) and per IP (login). | `ratelimit.py` |
| **Errors** | One JSON shape with a stable `code` and a `request_id`. Stack traces stay in the logs. | `errors.py` |
| **Observability** | JSON logs tagged with the request id; `/healthz` (liveness), `/readyz` (DB + vectors + LLM), `/metrics` (Prometheus, incl. a histogram of top-1 retrieval distance for tuning the refusal threshold). | `logging_setup.py`, `middleware.py`, `metrics.py`, `routers/system.py` |
| **Audit** | Append-only log of logins, uploads, deletes, and which documents each answer used (never the question text). | `deps.audit`, `models.AuditLog` |
| **Container hardening** | Non-root user, read-only filesystem, all capabilities dropped, no-new-privileges, memory limit. | `docker-compose.yml` |
| **CPU model warm-up** | Model kept loaded (`keep_alive`) and pre-loaded at startup; otherwise the first question waits ~2 minutes. | `services/llm.py`, `main.py` |

## 4. Frontend notes

- **Streaming over `fetch`**, not `EventSource` (which can't POST). `api/stream.ts` parses SSE incrementally and keeps a partial event in a buffer until the rest arrives.
- **Server state vs. UI state**: documents and conversations live in React Query (cached, auto-refreshed; documents poll only while something is indexing). The live chat is a small reducer-style hook (`useChat`).
- **Markdown from an LLM is untrusted**: `react-markdown` doesn't render raw HTML, images are disallowed, and every model-produced link is rendered as plain text.
- **Resilience**: a 401 anywhere clears the cache and shows login; an `ErrorBoundary` prevents a blank page; network failures get readable messages; optimistic feedback rolls back on failure.
- **Accessibility**: labelled controls, keyboard-first composer, `aria-live` streaming region, visible focus, `prefers-reduced-motion`, light/dark themes.

## 5. Tuning the quality (this is where RAG work really happens)

- `RAG_MAX_DISTANCE`: too high → answers from irrelevant text; too low → refuses answerable questions. Watch `rag_retrieval_top_distance` and thumbs-down feedback.
- `RAG_CHUNK_SIZE` / `RAG_CHUNK_OVERLAP`: measure with `backend/scripts/evaluate.py` on your own question set.
- A bigger LLM (`RAG_LLM_MODEL=qwen2.5:7b`) improves answer wording; retrieval quality is independent of it.

## 6. Known limits / what to do before real scale

- **SQLite + local Chroma + one worker**: fine for a team on one machine. Past that, move metadata to Postgres (set `RAG_DATABASE_URL`, add the driver) and vectors to a server (Qdrant/pgvector), then run several backend replicas behind the proxy and move the rate limiter to Redis.
- **No migrations yet**: tables are created at startup. Add Alembic *before* the first schema change in production.
- **Scanned PDFs** are rejected with a clear message (no OCR).
- **Follow-up questions** ("what about the second one?") are retrieved using only the new message. A query-rewrite step would fix that at the cost of an extra LLM call.
- **TLS** is terminated outside this stack (put it behind a reverse proxy/load balancer and set `RAG_COOKIE_SECURE=true`).
