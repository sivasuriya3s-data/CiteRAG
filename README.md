# Document Q&A with Citations

Upload PDFs, ask questions in plain English, and get answers **only from your documents**, each with the source file and page. If the evidence isn't there, the app says "I don't know" instead of guessing.

Everything is open source and runs locally: no cloud APIs, no API keys.

---

## Features

**Answers you can trust**
- Answers are grounded in retrieved passages, with numbered citations `[1]`, `[2]`.
- Click a citation to see the passage, its page, and a relevance score, or open the original PDF at that page.
- Weak evidence triggers a refusal **before** the model is called, so it cannot hallucinate.
- Answers stream token by token. A Stop button cancels generation; partial answers are kept.

**Working with documents**
- Drag-and-drop PDF upload with live status: queued, indexing, ready, or failed with a reason.
- Limit a question to the documents you tick, or search everything.
- Duplicate detection, per-user quota, size and page limits, content (not filename) validation.

**Conversations**
- History is saved per user, with search, rename and delete.
- Follow-up questions use recent turns as context.
- Export any conversation to Markdown, sources included.
- Regenerate an answer; thumbs up/down feedback on every answer.

**Accounts and admin**
- Sign-in with secure sessions. Every user sees only their own documents and conversations.
- Admins can add users and deactivate or reactivate them (takes effect immediately).

**UI**
- Light, dark or system theme. Responsive down to phone width. Keyboard-friendly and screen-reader labelled.

---

## Tech stack (all open source)

| Area | Technology | Role |
|---|---|---|
| Frontend | React 18, TypeScript, Vite | Single-page app |
| | TanStack Query | Server-state cache, polling |
| | react-markdown | Safe rendering of model output |
| | Vitest | Unit tests |
| Gateway | nginx (unprivileged) | Serves the UI, proxies `/api`, security headers, streaming-friendly |
| Backend | Python 3.12, FastAPI, Uvicorn | REST API and Server-Sent Events |
| | SQLAlchemy 2, SQLite (WAL) | Users, documents, conversations, audit log |
| | PyJWT, scrypt (stdlib) | Sessions, password hashing |
| | pydantic-settings | Validated environment configuration |
| | prometheus-client | Metrics |
| RAG | PyMuPDF | PDF text extraction per page |
| | sentence-transformers, `BAAI/bge-small-en-v1.5` | Embeddings (CPU) |
| | ChromaDB | Vector search (cosine) |
| | Ollama, `llama3.2:3b` | Local LLM |
| Delivery | Docker, Docker Compose | Four containers, hardened |
| Testing | pytest, Playwright | API tests, real-browser end-to-end check |

---

## Architecture

```
┌─────────┐     ┌────────────────┐     ┌──────────────────────────────┐     ┌──────────┐
│ Browser │────▶│ web (nginx)    │────▶│ backend (FastAPI)            │────▶│ ollama   │
│ React   │     │ :8501 → :8080  │/api │  auth · RAG · ingestion      │ LLM │ llama3.2 │
└─────────┘     │ static + proxy │     │  SQLite · Chroma · PDF files │     └──────────┘
                └────────────────┘     └──────────────────────────────┘
                   only published port        internal network only
```

### Ingestion (runs in a background worker)

```
PDF upload ─▶ validate (magic bytes, size, dedupe) ─▶ save to disk ─▶ 202 Accepted
                                                              │
              extract text per page ◀─────────────────────────┘
                     │
        split into overlapping word chunks (200 words, 40 overlap)
                     │
        embed chunks (bge-small) ─▶ store in Chroma with {doc_id, owner_id, filename, page}
                     │
        mark document "ready"  (the UI polls status)
```

### Answering a question

```
question ─▶ embed ─▶ Chroma search, filtered by owner (and optional selected documents)
                         │
          best distance > 0.55?  ──yes──▶ "I don't know…"  (no LLM call, ~50 ms)
                         │ no
          build prompt: rules + recent history + numbered passages + question
                         │
          Ollama streams tokens ─▶ SSE ─▶ browser (citations become clickable chips)
                         │
          save answer + sources + latency + token usage; write audit entry
```

Why it works this way:
- **Chunking** keeps retrieval precise, and **overlap** keeps sentences that straddle a boundary intact.
- **The refusal threshold** is the main anti-hallucination control, and it is decided outside the model.
- **Citations come from retrieval metadata**, not from the model's text, so a made-up `[9]` is never turned into a link.
- **Access control lives in the retrieval filter**, not the prompt: another user's text never reaches the model.

More depth, including the tuning guide, is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Project structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            app factory, startup, admin bootstrap
│   │   ├── config.py          validated settings (RAG_* env vars)
│   │   ├── routers/           auth · documents · conversations · chat (SSE) · admin · system
│   │   ├── services/          chunking · embeddings · vectorstore · llm · rag · ingestion
│   │   ├── models.py          database tables
│   │   ├── schemas.py         request/response contracts
│   │   ├── security.py        password hashing, tokens
│   │   ├── deps.py            auth, CSRF check, audit helper
│   │   ├── middleware.py      request id, security headers, metrics, access log
│   │   ├── ratelimit.py       sliding-window limiter
│   │   ├── errors.py          one JSON error shape
│   │   └── metrics.py         Prometheus metrics
│   ├── tests/                 26 API tests with fake model backends
│   ├── scripts/               dtest.sh (tests in Docker), evaluate.py (chunk-size experiment)
│   └── Dockerfile             multi-stage: base · test · runtime
├── frontend/
│   ├── src/                   App, components, hooks, API client, SSE parser
│   ├── nginx/                 server config and security headers
│   └── Dockerfile             builds, tests and typechecks, then serves with nginx
├── e2e/                       Playwright real-browser check
├── docs/ARCHITECTURE.md       design notes and tuning guide
├── docker-compose.yml
└── .env.example
```

---

## Quick start

**Requirements:** Docker with Compose (on Windows, run the commands inside WSL). About 8 GB RAM free and 6 GB disk for images and models.

```bash
# 1. Configure secrets
cp .env.example .env
#    then edit .env:
#      RAG_JWT_SECRET      random string, 32+ chars   (openssl rand -hex 32)
#      RAG_ADMIN_PASSWORD  12+ chars; creates the first admin on first start

# 2. Build and start (the first run downloads the model, a few GB)
docker compose up -d --build

# 3. Open the app
#    http://localhost:8501    sign in as RAG_ADMIN_EMAIL / RAG_ADMIN_PASSWORD
```

Useful commands:

```bash
docker compose ps                     # health of all services
docker compose logs -f backend        # JSON logs
docker compose down                   # stop (data is kept in volumes)
docker compose down -v                # stop AND delete all data and downloaded models
docker compose up -d --build web      # rebuild only the frontend after a UI change
```

> The first answer after a long idle can take over a minute while the model loads into memory. The backend pre-loads it at startup and keeps it loaded for 30 minutes, and the UI shows progress while it waits.

### Local development (without rebuilding images)

```bash
# backend
cd backend && pip install -r requirements-dev.txt
RAG_ENV=dev RAG_ADMIN_PASSWORD=devpassword123 uvicorn app.main:create_app --factory --reload

# frontend (proxies /api to localhost:8000)
cd frontend && npm install && npm run dev        # http://localhost:5173
```

---

## Configuration

All settings are environment variables prefixed `RAG_`. Common ones:

| Variable | Default | Meaning |
|---|---|---|
| `RAG_ENV` | `dev` | `prod` refuses to start with the dev secret or a missing admin password |
| `RAG_JWT_SECRET` | dev value | Signs sessions. **Required in prod**, 32+ chars |
| `RAG_ADMIN_EMAIL` / `RAG_ADMIN_PASSWORD` | `admin@example.com` / none | First admin, created if absent |
| `RAG_COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |
| `RAG_LLM_MODEL` | `llama3.2:3b` | Any Ollama model, for example `qwen2.5:7b` |
| `RAG_CHUNK_SIZE` / `RAG_CHUNK_OVERLAP` | `200` / `40` | Words per chunk and overlap |
| `RAG_TOP_K` | `4` | Passages retrieved per question (lower is faster) |
| `RAG_MAX_DISTANCE` | `0.55` | Refuse when the best passage is farther than this |
| `RAG_MAX_UPLOAD_MB` | `25` | Upload size limit |
| `RAG_MAX_DOCS_PER_USER` | `50` | Per-user document quota |
| `RAG_CHAT_RATE_PER_MIN` | `20` | Questions per user per minute |
| `RAG_LLM_CONCURRENCY` | `1` | Simultaneous generations (CPU = 1) |

The full list is in [backend/app/config.py](backend/app/config.py).

---

## API overview

Interactive docs are at `/api/docs` when `RAG_ENV` is not `prod`. Everything is under `/api` and authenticated by session cookie (or `Authorization: Bearer`), except login and config.

| Method & path | Purpose |
|---|---|
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | Session |
| `GET/POST /api/documents`, `GET/DELETE /api/documents/{id}` | List, upload (202), inspect, delete |
| `GET /api/documents/{id}/file` | Original PDF (open at `#page=N`) |
| `POST /api/chat/stream` | Ask a question; Server-Sent Events: `meta`, `sources`, `token`, `done`, `error` |
| `GET /api/conversations`, `GET/PATCH/DELETE /api/conversations/{id}` | History |
| `POST /api/messages/{id}/feedback` | Thumbs up/down |
| `GET/POST /api/admin/users`, `POST /api/admin/users/{id}/(de)activate` | Admin only |
| `GET /api/config` | Public limits for the UI |

Errors always look like `{"error": {"code", "message", "request_id"}}`.

Operational endpoints (internal network only; nginx returns 404 for them): `/healthz` (liveness), `/readyz` (database, vector store and LLM), `/metrics` (Prometheus).

---

## Security

- Passwords hashed with scrypt; the same error and timing for unknown user vs wrong password.
- Session in an **httpOnly, SameSite=Strict** cookie. State-changing requests also need `X-Requested-With` (CSRF defence).
- **Per-user isolation** at every layer: database queries, vector filter, file downloads. Other users' IDs return 404.
- Uploads: streamed with a size cap, `%PDF-` magic-byte check, sanitized filename, SHA-256 dedupe.
- Retrieved text is fenced as untrusted in the prompt. Model output is rendered as Markdown with no raw HTML, no images, and no model-supplied links.
- Rate limits on login, upload and chat. CSP, `X-Frame-Options`, `nosniff` and related headers.
- Containers: non-root, read-only filesystem, all capabilities dropped, memory limit; only nginx is published.
- Append-only audit log: logins, uploads, deletes, which documents each answer used (never question text).

## Observability

- **Logs:** one JSON line per event, tagged with a request id that is also returned in the `X-Request-ID` header and error bodies.
- **Metrics:** HTTP rate and latency, chat outcomes (answered, refused, error, cancelled, busy), LLM tokens, ingestion outcomes, and a histogram of the best retrieval distance. Use it to tune `RAG_MAX_DISTANCE`.

## Testing

```bash
bash backend/scripts/dtest.sh        # backend tests inside Docker (fake embedder/LLM, runs in seconds)
bash e2e/run.sh                      # real-browser end-to-end check against the running stack
docker compose build web             # runs frontend unit tests + typecheck as part of the build
```

The backend tests cover authentication, CSRF, upload validation, the full upload-to-cited-answer flow, refusal without calling the LLM, document scoping, and two-user data isolation. The browser check covers sign-in and out, reload persistence, scoping, streaming, export, the theme toggle, the admin panel, and mobile layout.

To compare chunk sizes on your own documents, see [backend/scripts/evaluate.py](backend/scripts/evaluate.py).

---

## Known limits

- **Speed:** on CPU only, a full answer takes roughly 45-60 s. Refusals are instant. Use a GPU, a smaller context (`RAG_TOP_K=3`), or a hosted model to speed this up.
- **Scale:** SQLite, local Chroma and a single worker suit a team on one machine. For more, move to Postgres and a vector server (Qdrant or pgvector), move the rate limiter to Redis, and run several replicas.
- **No database migrations yet.** Tables are created at startup. Add Alembic before the first schema change in production.
- **Scanned PDFs** are rejected (no OCR).
- **Follow-ups** are retrieved using only the latest message; a query-rewrite step would improve this.
- **HTTPS** is not terminated by this stack. Put it behind a TLS proxy and set `RAG_COOKIE_SECURE=true`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Page stays on "Loading…" | Hard-refresh (Ctrl+Shift+R) to pick up the latest build |
| First answer is very slow | The model is loading into RAM; wait for the progress dots. Later answers are faster |
| `port is already allocated` on 8501 | Stop whatever uses 8501, or change the mapping in `docker-compose.yml` |
| Document shows "Failed" | The reason is printed under the file name: scanned PDF, password-protected, or unreadable |
| Backend restarts at boot in prod | A required setting is missing or too weak; check `docker compose logs backend` |
| Forgot admin password | Create another admin from a signed-in admin, or reset by removing the `backend_data` volume (deletes all data) |
