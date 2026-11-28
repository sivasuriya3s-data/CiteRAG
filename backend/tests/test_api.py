import pytest

from app.config import Settings
from app.services.chunking import chunk_words
from app.services.ingestion import IngestError, parse_pdf
from tests.conftest import ADMIN, ask, make_pdf, upload

SQL = "The Text-to-SQL project uses PostgreSQL or SQLite as its database and SQLAlchemy for access."
RERANK = "Hybrid search merges BM25 keyword results with vector results using reciprocal rank fusion."


# ------------------------------------------------------------------ units
def test_chunking_overlap_and_coverage():
    words = [f"w{i}" for i in range(100)]
    chunks = list(chunk_words(" ".join(words), size=40, overlap=10))
    assert chunks[0].split()[:2] == ["w0", "w1"]
    assert chunks[1].split()[0] == "w30"                      # step = size - overlap
    assert chunks[-1].split()[-1] == "w99"                    # nothing dropped at the end
    with pytest.raises(ValueError):
        list(chunk_words("a b c", size=5, overlap=5))


def test_prod_refuses_insecure_config():
    with pytest.raises(ValueError):
        Settings(_env_file=None, env="prod")                                   # default secret
    with pytest.raises(ValueError):
        Settings(_env_file=None, env="prod", jwt_secret="y" * 40)              # no admin password
    Settings(_env_file=None, env="prod", jwt_secret="y" * 40, admin_password="long-enough-password")


def test_parse_pdf_rejects_garbage(tmp_path):
    p = tmp_path / "x.pdf"
    p.write_bytes(b"%PDF-1.4 not really a pdf")
    with pytest.raises(IngestError):
        parse_pdf(str(p), 10)


# ------------------------------------------------------------------ auth
def test_requires_login(app):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    assert c.get("/api/documents").status_code == 401
    assert c.get("/api/documents").json()["error"]["code"] == "not_authenticated"


def test_login_wrong_password_is_generic(app):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    bad_pw = c.post("/api/auth/login", json={"email": ADMIN[0], "password": "nope"})
    bad_user = c.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope"})
    assert bad_pw.status_code == bad_user.status_code == 401
    assert bad_pw.json()["error"]["message"] == bad_user.json()["error"]["message"]     # no user enumeration


def test_cookie_requests_need_csrf_header(app, client):
    del client.headers["X-Requested-With"]
    r = client.delete("/api/conversations/whatever")                   # any state-changing method
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"
    assert client.get("/api/auth/me").status_code == 200               # safe methods don't need it


def test_session_cookie_flags(app):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_non_admin_cannot_manage_users(second_user):
    assert second_user.get("/api/admin/users").status_code == 403


def test_login_rate_limit(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from tests.conftest import FakeEmbedder, FakeLLM
    s = Settings(_env_file=None, env="test", data_dir=tmp_path, login_rate_per_min=3, warmup=False)
    c = TestClient(create_app(s, embedder=FakeEmbedder(), llm=FakeLLM()))
    codes = [c.post("/api/auth/login", json={"email": "a@b.co", "password": "x"}).status_code for _ in range(5)]
    assert codes[:3] == [401] * 3 and codes[3:] == [429, 429]


# ------------------------------------------------------------------ documents
def test_upload_ingests_and_lists(client):
    r = upload(client, make_pdf(SQL, RERANK))
    assert r.status_code == 202
    docs = client.get("/api/documents").json()
    assert docs[0]["status"] == "ready" and docs[0]["pages"] == 2 and docs[0]["chunks"] >= 2


def test_upload_validation(client):
    assert upload(client, b"just text, not a pdf").status_code == 415
    assert upload(client, b"%PDF-" + b"0" * (1024 * 1024 + 10)).status_code == 413     # limit is 1 MB in tests
    same = make_pdf(SQL)                                    # make_pdf embeds a random ID, so reuse the bytes
    assert upload(client, same).status_code == 202
    dup = upload(client, same, name="renamed.pdf")           # same content, different name => still a duplicate
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate"


def test_unreadable_pdf_is_marked_failed_with_reason(client):
    r = upload(client, b"%PDF-1.4 broken")
    assert r.status_code == 202
    d = client.get("/api/documents").json()[0]
    assert d["status"] == "failed" and d["error"]


def test_path_traversal_in_filename_is_neutralised(client):
    r = upload(client, make_pdf(SQL), name="../../etc/passwd.pdf")
    assert r.json()["filename"] == "passwd.pdf"


def test_delete_removes_document_and_chunks(client, app):
    doc = upload(client, make_pdf(SQL)).json()
    assert app.state.c.vectors.count() > 0
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert app.state.c.vectors.count() == 0
    assert client.get(f"/api/documents/{doc['id']}").status_code == 404
    assert not (app.state.c.settings.upload_dir / f"{doc['id']}.pdf").exists()


def test_download_original_pdf(client):
    doc = upload(client, make_pdf(SQL)).json()
    r = client.get(f"/api/documents/{doc['id']}/file")
    assert r.status_code == 200 and r.content.startswith(b"%PDF-")
    assert r.headers["content-disposition"].startswith("inline")


# ------------------------------------------------------------------ chat
def test_answer_streams_with_citations(client, llm):
    doc = upload(client, make_pdf("Intro page about nothing.", SQL)).json()
    ev = ask(client, "Which database does the Text-to-SQL project use?")
    assert [k for k in ev] == ["meta", "sources", "token", "done"]
    src = ev["sources"][0]["sources"]
    assert src[0]["doc_id"] == doc["id"] and src[0]["page"] == 2 and src[0]["n"] == 1
    assert "".join(t["text"] for t in ev["token"]) == "The answer is here [1]."
    assert ev["done"][0]["refused"] is False and ev["done"][0]["usage"]["completion_tokens"] == 5
    # the prompt really contained the retrieved passage, fenced as untrusted context
    prompt = llm.calls[0][-1]["content"]
    assert "<context>" in prompt and "PostgreSQL" in prompt


def test_unanswerable_question_is_refused_without_calling_llm(client, llm):
    upload(client, make_pdf(SQL))
    ev = ask(client, "What is the capital of France?")
    assert ev["done"][0]["refused"] is True
    assert ev["sources"][0]["sources"] == []
    assert llm.calls == []                                  # refusal is decided before the LLM is involved


def test_conversation_is_persisted_and_history_reused(client, llm):
    upload(client, make_pdf(SQL))
    first = ask(client, "The Text-to-SQL project uses which database?")
    cid = first["meta"][0]["conversation_id"]
    ask(client, "And what does the Text-to-SQL project use for database access?", cid)
    conv = client.get(f"/api/conversations/{cid}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    assert conv["messages"][1]["sources"][0]["page"] == 1
    roles = [m["role"] for m in llm.calls[1]]
    assert roles == ["system", "user", "assistant", "user"]          # earlier turn is sent as history


def test_llm_failure_yields_error_event_and_saves_state(client, llm):
    upload(client, make_pdf(SQL))
    llm.fail = True
    ev = ask(client, "The Text-to-SQL project uses which database?")
    assert ev["error"][0]["code"] == "internal_error" and "boom" not in str(ev)    # no internals leaked
    cid = ev["meta"][0]["conversation_id"]
    msgs = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert msgs[-1]["status"] == "error"


def test_question_validation(client):
    r = client.post("/api/chat/stream", json={"question": "   "})
    assert r.status_code == 422
    r = client.post("/api/chat/stream", json={"question": "x" * 5000})
    assert r.status_code == 422


def test_feedback(client):
    upload(client, make_pdf(SQL))
    cid = ask(client, "The Text-to-SQL project uses which database?")["meta"][0]["conversation_id"]
    mid = client.get(f"/api/conversations/{cid}").json()["messages"][1]["id"]
    assert client.post(f"/api/messages/{mid}/feedback", json={"value": 1}).status_code == 204
    assert client.get(f"/api/conversations/{cid}").json()["messages"][1]["feedback"] == 1
    assert client.post(f"/api/messages/{mid}/feedback", json={"value": 7}).status_code == 422


# ------------------------------------------------------------------ isolation (the important one)
def test_users_cannot_see_or_retrieve_each_others_data(client, second_user, llm):
    doc = upload(client, make_pdf(SQL)).json()
    cid = ask(client, "The Text-to-SQL project uses which database?")["meta"][0]["conversation_id"]

    # Bob sees none of Alice's metadata ...
    assert second_user.get("/api/documents").json() == []
    assert second_user.get(f"/api/documents/{doc['id']}").status_code == 404
    assert second_user.get(f"/api/documents/{doc['id']}/file").status_code == 404
    assert second_user.delete(f"/api/documents/{doc['id']}").status_code == 404
    assert second_user.get(f"/api/conversations/{cid}").status_code == 404
    # ... and retrieval cannot leak her chunks into HIS answers, even for an identical question.
    llm.calls.clear()
    ev = ask(second_user, "The Text-to-SQL project uses which database?")
    assert ev["done"][0]["refused"] is True and ev["sources"][0]["sources"] == [] and llm.calls == []
    # Bob cannot continue Alice's conversation either.
    r = second_user.post("/api/chat/stream", json={"question": "hi there", "conversation_id": cid})
    assert r.status_code == 404


def test_chat_can_be_scoped_to_selected_documents(client, second_user):
    a = upload(client, make_pdf(SQL), name="a.pdf").json()
    b = upload(client, make_pdf(RERANK), name="b.pdf").json()
    q = "The Text-to-SQL project uses which database?"
    # Scoped to the document that contains the answer -> answered, only that doc cited.
    ev = ask_scoped(client, q, [a["id"]])
    assert ev["done"][0]["refused"] is False and {s["doc_id"] for s in ev["sources"][0]["sources"]} == {a["id"]}
    # Scoped to the *other* document -> the answer isn't there -> refused.
    assert ask_scoped(client, q, [b["id"]])["done"][0]["refused"] is True
    # Scoping to someone else's document id can never widen access.
    other = second_user.get("/api/documents").json()
    assert other == []
    assert ask_scoped(second_user, q, [a["id"]])["done"][0]["refused"] is True


def test_admin_can_deactivate_and_reactivate(client, second_user):
    users = {u["email"]: u for u in client.get("/api/admin/users").json()}
    bob = users["bob@example.com"]
    assert client.post(f"/api/admin/users/{bob['id']}/deactivate").status_code == 204
    assert second_user.get("/api/auth/me").status_code == 401           # takes effect immediately
    assert client.post(f"/api/admin/users/{bob['id']}/activate").status_code == 204
    assert second_user.get("/api/auth/me").status_code == 200


def ask_scoped(c, question, doc_ids):
    import json
    events: dict[str, list] = {}
    with c.stream("POST", "/api/chat/stream", json={"question": question, "doc_ids": doc_ids}) as r:
        assert r.status_code == 200, r.read()
        name = None
        for line in r.iter_lines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                events.setdefault(name, []).append(json.loads(line[5:]))
    return events


# ------------------------------------------------------------------ ops
def test_health_ready_metrics(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz")
    assert ready.status_code == 200 and ready.json()["checks"]["database"] == "ok"
    upload(client, make_pdf(SQL))
    ask(client, "The Text-to-SQL project uses which database?")
    m = client.get("/metrics").text
    assert "rag_chat_total" in m and 'rag_chat_total{outcome="answered"}' in m
    assert "rag_retrieval_top_distance" in m


def test_errors_have_one_shape_and_request_id(client):
    r = client.get("/api/documents/nope")
    body = r.json()["error"]
    assert r.status_code == 404 and body["code"] == "not_found" and body["request_id"] == r.headers["x-request-id"]
    assert r.headers["x-content-type-options"] == "nosniff"
