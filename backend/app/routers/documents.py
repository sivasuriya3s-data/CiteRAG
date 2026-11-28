import hashlib
import re
import uuid

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..container import Container
from ..deps import audit, client_ip, container, current_user
from ..errors import ApiError
from ..models import Document, User
from ..schemas import DocumentOut

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _clean_name(name: str | None) -> str:
    base = (name or "document.pdf").replace("\\", "/").split("/")[-1]     # strip any path components
    base = re.sub(r"[^\w.\- ()]+", "_", base).strip(" .") or "document.pdf"
    return base[:200]


def _get_owned(db, doc_id: str, user: User) -> Document:
    doc = db.get(Document, doc_id)
    if not doc or doc.owner_id != user.id:               # 404, not 403: don't reveal that it exists
        raise ApiError(404, "not_found", "Document not found.")
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(user: User = Depends(current_user), c: Container = Depends(container)):
    with c.session() as db:
        return db.scalars(select(Document).where(Document.owner_id == user.id)
                          .order_by(Document.created_at.desc())).all()


@router.post("", response_model=DocumentOut, status_code=202)
async def upload(file: UploadFile, request: Request, user: User = Depends(current_user),
                 c: Container = Depends(container)):
    s = c.settings
    c.limiter.check(f"upload:{user.id}", s.upload_rate_per_min)
    name = _clean_name(file.filename)
    with c.session() as db:
        if db.scalar(select(func.count()).select_from(Document).where(Document.owner_id == user.id)) >= s.max_docs_per_user:
            raise ApiError(409, "quota_exceeded", f"Document limit reached ({s.max_docs_per_user}). Delete one first.")

    s.upload_dir.mkdir(parents=True, exist_ok=True)
    tmp = s.upload_dir / f".{uuid.uuid4().hex}.part"
    limit, size, sha = s.max_upload_mb * 1024 * 1024, 0, hashlib.sha256()
    try:
        with open(tmp, "wb") as out:
            first = True
            while chunk := await file.read(1024 * 1024):      # stream to disk: never hold the whole file in RAM
                if first and not chunk.startswith(b"%PDF-"):  # trust content, not the filename or Content-Type
                    raise ApiError(415, "unsupported_type", "Only PDF files are supported.")
                first = False
                size += len(chunk)
                if size > limit:
                    raise ApiError(413, "too_large", f"File exceeds {s.max_upload_mb} MB.")
                sha.update(chunk)
                out.write(chunk)
        if size == 0:
            raise ApiError(400, "empty_file", "The file is empty.")

        doc = Document(owner_id=user.id, filename=name, sha256=sha.hexdigest(), size_bytes=size)
        with c.session() as db:
            existing = db.scalar(select(Document).where(Document.owner_id == user.id, Document.sha256 == doc.sha256))
            if existing:
                raise ApiError(409, "duplicate", f"You already uploaded this file as “{existing.filename}”.")
            db.add(doc)
            try:
                db.commit()
            except IntegrityError:                           # two identical uploads racing
                raise ApiError(409, "duplicate", "You already uploaded this file.")
        tmp.replace(s.upload_dir / f"{doc.id}.pdf")
    finally:
        tmp.unlink(missing_ok=True)

    audit(c, user.id, "document_upload", client_ip(request, c), doc_id=doc.id, filename=name, bytes=size)
    c.ingestor.submit(doc.id)
    with c.session() as db:
        return db.get(Document, doc.id)


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: str, user: User = Depends(current_user), c: Container = Depends(container)):
    with c.session() as db:
        return _get_owned(db, doc_id, user)


@router.get("/{doc_id}/file")
def download(doc_id: str, user: User = Depends(current_user), c: Container = Depends(container)):
    """Serve the original PDF so a citation can open the exact page (#page=N)."""
    with c.session() as db:
        doc = _get_owned(db, doc_id, user)
    path = c.settings.upload_dir / f"{doc.id}.pdf"
    if not path.exists():
        raise ApiError(404, "not_found", "File is no longer available.")
    return FileResponse(path, media_type="application/pdf", filename=doc.filename,
                        content_disposition_type="inline", headers={"Cache-Control": "private, max-age=300"})


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: str, request: Request, user: User = Depends(current_user),
                    c: Container = Depends(container)):
    with c.session() as db:
        doc = _get_owned(db, doc_id, user)
        name = doc.filename
        db.delete(doc)
        db.commit()
    c.vectors.delete_doc(doc_id)                      # chunks first-class citizens of the delete
    (c.settings.upload_dir / f"{doc_id}.pdf").unlink(missing_ok=True)
    audit(c, user.id, "document_delete", client_ip(request, c), doc_id=doc_id, filename=name)
