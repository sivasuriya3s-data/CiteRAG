"""Test harness: a real app (real DB, real Chroma, real PDF parsing) with a fake embedder and fake LLM,
so the whole suite runs in seconds with no model downloads."""
import hashlib
import math
import re

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.llm import Token, Usage

ADMIN = ("admin@example.com", "Adm1n-passw0rd!")
H = {"X-Requested-With": "fetch"}


class FakeEmbedder:
    """Hashing bag-of-words: texts sharing words get similar vectors, unrelated texts are orthogonal."""
    DIM = 256

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * self.DIM
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.DIM] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class FakeLLM:
    def __init__(self):
        self.calls: list[list[dict]] = []
        self.fail = False

    async def stream(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("boom")
        for w in ["The ", "answer ", "is ", "here ", "[1]."]:
            yield Token(w)
        yield Usage(10, 5)

    async def health(self):
        return True, "ok"

    async def warmup(self):
        pass


def make_pdf(*pages: str) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 780), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def app(tmp_path, llm):
    settings = Settings(_env_file=None, env="test", data_dir=tmp_path, jwt_secret="x" * 40,
                        admin_email=ADMIN[0], admin_password=ADMIN[1], warmup=False, ingest_sync=True,
                        max_upload_mb=1, chat_rate_per_min=1000, login_rate_per_min=1000)
    return create_app(settings, embedder=FakeEmbedder(), llm=llm)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        c.headers.update(H)
        r = c.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
        assert r.status_code == 200, r.text
        yield c


@pytest.fixture
def second_user(app, client):
    """A second, separate user with their own cookie jar (to test data isolation)."""
    r = client.post("/api/admin/users", json={"email": "bob@example.com", "password": "Bobs-long-passw0rd"})
    assert r.status_code == 201, r.text
    c2 = TestClient(app)
    c2.headers.update(H)
    assert c2.post("/api/auth/login", json={"email": "bob@example.com", "password": "Bobs-long-passw0rd"}).status_code == 200
    return c2


def upload(c, pdf: bytes, name="doc.pdf"):
    return c.post("/api/documents", files={"file": (name, pdf, "application/pdf")})


def ask(c, question, conversation_id=None):
    """Consume the SSE stream and return {event: [data, ...]}."""
    import json
    events: dict[str, list] = {}
    with c.stream("POST", "/api/chat/stream", json={"question": question, "conversation_id": conversation_id}) as r:
        assert r.status_code == 200, r.read()
        name = None
        for line in r.iter_lines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                events.setdefault(name, []).append(json.loads(line[5:]))
    return events
