"""Vector store (Chroma). Every chunk carries owner_id, and EVERY query filters on it.

Access control belongs in the retrieval filter, not in the prompt: a chunk the user may not see
must never reach the model in the first place.
"""
from dataclasses import dataclass

import chromadb
from chromadb.config import Settings as ChromaSettings


@dataclass
class Hit:
    doc_id: str
    filename: str
    page: int
    distance: float      # cosine distance: 0 identical ... 2 opposite
    text: str


@dataclass
class ChunkIn:
    page: int
    text: str


class VectorStore:
    def __init__(self, path: str):
        self.client = chromadb.PersistentClient(path=path, settings=ChromaSettings(anonymized_telemetry=False))
        self.col = self.client.get_or_create_collection("chunks", metadata={"hnsw:space": "cosine"})

    def add(self, doc_id: str, owner_id: str, filename: str, chunks: list[ChunkIn],
            embeddings: list[list[float]]) -> None:
        for i in range(0, len(chunks), 128):          # batch: Chroma limits request size
            part = slice(i, i + 128)
            self.col.upsert(
                ids=[f"{doc_id}:{j}" for j in range(i, min(i + 128, len(chunks)))],
                documents=[c.text for c in chunks[part]],
                embeddings=embeddings[part],
                metadatas=[{"doc_id": doc_id, "owner_id": owner_id, "filename": filename, "page": c.page}
                           for c in chunks[part]],
            )

    def delete_doc(self, doc_id: str) -> None:
        self.col.delete(where={"doc_id": doc_id})

    def query(self, embedding: list[float], owner_id: str, k: int, doc_ids: list[str] | None = None) -> list[Hit]:
        # The owner filter is ALWAYS present. A doc scope can only narrow it, never widen it, so passing
        # someone else's document id simply matches nothing.
        where: dict = {"owner_id": owner_id}
        if doc_ids:
            where = {"$and": [{"owner_id": owner_id}, {"doc_id": {"$in": doc_ids}}]}
        r = self.col.query(query_embeddings=[embedding], n_results=k, where=where)
        return [Hit(m["doc_id"], m["filename"], m["page"], d, t)
                for t, m, d in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])]

    def count(self) -> int:
        return self.col.count()
