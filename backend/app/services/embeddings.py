"""Embedding model behind a tiny interface, so tests can swap in a fake and the model can be swapped later."""
import threading
from typing import Protocol


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        self.model_name = model_name
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:                       # load once even if two threads arrive together
            if self._model is None:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        # normalized => unit vectors, so cosine similarity is a plain dot product
        return self._load().encode(texts, normalize_embeddings=True, show_progress_bar=False,
                                   batch_size=32).tolist()
