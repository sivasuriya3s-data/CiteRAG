"""Measure retrieval quality: hit rate@k for several chunk sizes, so choices are proven, not guessed.

Run inside the backend container (it has the models and dependencies):
  docker compose run --rm --no-deps -v ./eval:/eval:ro --entrypoint python backend \
      -m scripts.evaluate /eval/your.pdf /eval/tests.json

tests.json:  [{"question": "Which DB does Text-to-SQL use?", "page": 5}, ...]   (page where the answer lives)

hit rate@k = fraction of questions whose correct page appears among the top-k retrieved chunks.
"""
import json
import sys
import tempfile

import pymupdf

from app.config import Settings
from app.services.chunking import chunk_words
from app.services.embeddings import SentenceTransformerEmbedder
from app.services.vectorstore import ChunkIn, VectorStore


def main(pdf_path: str, tests_path: str) -> None:
    s = Settings(_env_file=None)
    tests = json.load(open(tests_path))
    embedder = SentenceTransformerEmbedder(s.embed_model)
    with pymupdf.open(pdf_path) as doc:
        pages = [(i, p.get_text().strip()) for i, p in enumerate(doc, 1)]
    qvecs = embedder.embed([t["question"] for t in tests])

    for size in (100, 200, 400):
        with tempfile.TemporaryDirectory() as tmp:
            vs = VectorStore(tmp)
            chunks = [ChunkIn(n, c) for n, t in pages if t for c in chunk_words(t, size, size // 5)]
            vs.add("eval", "eval", "eval.pdf", chunks, embedder.embed([c.text for c in chunks]))
            hits = sum(any(h.page == t["page"] for h in vs.query(v, "eval", s.top_k)) for t, v in zip(tests, qvecs))
        print(f"chunk_size={size:4d}  chunks={len(chunks):4d}  hit_rate@{s.top_k} = {hits}/{len(tests)} = {hits / len(tests):.0%}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
