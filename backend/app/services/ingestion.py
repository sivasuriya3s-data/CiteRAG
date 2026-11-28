"""Document ingestion: PDF -> pages -> chunks -> embeddings -> vector store.

Runs in a background worker so uploads return immediately (HTTP 202) and the UI polls the status.
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pymupdf
from sqlalchemy import select

from ..config import Settings
from ..metrics import INGEST_TOTAL
from ..models import Document
from .chunking import chunk_words
from .embeddings import Embedder
from .vectorstore import ChunkIn, VectorStore

log = logging.getLogger("app.ingest")


class IngestError(Exception):
    """Raised with a message that is safe to show to the end user."""


@dataclass
class Page:
    number: int
    text: str


def parse_pdf(path: str, max_pages: int) -> list[Page]:
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise IngestError("File is not a readable PDF.") from e
    with doc:
        if doc.needs_pass:
            raise IngestError("Password-protected PDFs are not supported.")
        if doc.page_count > max_pages:
            raise IngestError(f"PDF has more than {max_pages} pages.")
        pages = [Page(i, p.get_text().strip()) for i, p in enumerate(doc, start=1)]
    pages = [p for p in pages if p.text]
    if not pages:
        raise IngestError("No extractable text found (scanned PDF? OCR is not supported yet).")
    return pages


class Ingestor:
    def __init__(self, settings: Settings, session_factory, embedder: Embedder, vectors: VectorStore):
        self.s, self.sf, self.embedder, self.vectors = settings, session_factory, embedder, vectors
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")  # one at a time: CPU-bound

    def submit(self, doc_id: str) -> None:
        if self.s.ingest_sync:
            self.process(doc_id)
        else:
            self.pool.submit(self.process, doc_id)

    def recover(self) -> int:
        """After a crash/restart, anything left pending or processing is re-queued."""
        with self.sf() as db:
            ids = db.scalars(select(Document.id).where(Document.status.in_(["pending", "processing"]))).all()
        for i in ids:
            self.submit(i)
        return len(ids)

    def shutdown(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)

    # ---------------------------------------------------------------- worker
    def _exists(self, doc_id: str) -> bool:
        with self.sf() as db:
            return db.get(Document, doc_id) is not None

    def _finish(self, doc_id: str, **fields) -> None:
        with self.sf() as db:
            doc = db.get(Document, doc_id)
            if doc:
                for k, v in fields.items():
                    setattr(doc, k, v)
                db.commit()

    def process(self, doc_id: str) -> None:
        with self.sf() as db:
            doc = db.get(Document, doc_id)
            if not doc:
                return
            doc.status = "processing"
            doc.error = None
            db.commit()
            owner_id, filename = doc.owner_id, doc.filename
        path = str(self.s.upload_dir / f"{doc_id}.pdf")
        try:
            pages = parse_pdf(path, self.s.max_pages)
            chunks = [ChunkIn(p.number, c) for p in pages
                      for c in chunk_words(p.text, self.s.chunk_size, self.s.chunk_overlap)]
            embeddings: list[list[float]] = []
            for i in range(0, len(chunks), 64):
                embeddings += self.embedder.embed([c.text for c in chunks[i:i + 64]])
            if not self._exists(doc_id):                 # deleted while we were working
                return
            self.vectors.delete_doc(doc_id)              # idempotent re-ingest
            self.vectors.add(doc_id, owner_id, filename, chunks, embeddings)
            if not self._exists(doc_id):                 # deleted during the write: clean up our chunks
                self.vectors.delete_doc(doc_id)
                return
            self._finish(doc_id, status="ready", pages=len(pages), chunks=len(chunks), error=None)
            INGEST_TOTAL.labels("ready").inc()
            log.info("ingested", extra={"doc_id": doc_id, "pages": len(pages), "chunks": len(chunks)})
        except IngestError as e:
            self._finish(doc_id, status="failed", error=str(e))
            INGEST_TOTAL.labels("rejected").inc()
        except Exception:
            log.exception("ingestion failed", extra={"doc_id": doc_id})
            self._finish(doc_id, status="failed", error="Processing failed unexpectedly. Please try again.")
            INGEST_TOTAL.labels("error").inc()
