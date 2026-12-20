"""
app/services/document_service.py
Document storage and lifecycle: upload (atomic file write + DB row), response shaping,
soft delete, restore and permanent purge. File and row never get out of step:
a failed database write removes the file, a purge removes both.
"""
import hashlib
import logging
import os
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import Conflict
from app.database.models import DocStatus, Document, User
from app.database.schemas import DocumentDetailOut, DocumentOut
from app.repositories.documents import DocumentRepository
from app.services.auth_service import audit
from app.utils.file_validator import validate_upload

log = logging.getLogger(__name__)


def file_path_of(doc: Document) -> Path:
    return Path(settings.upload_dir) / doc.storage_key


def save_upload(db: Session, user: User, filename: str, data: bytes, ip: str | None = None) -> Document:
    ext = validate_upload(filename, data)
    key = f"{uuid.uuid4().hex}{ext}"
    final = Path(settings.upload_dir) / key
    tmp = final.with_suffix(final.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, final)                                   # atomic on the same filesystem
    try:
        doc = DocumentRepository(db).create(
            user_id=user.id, filename=Path(filename).name[:255] or f"document{ext}", storage_key=key, file_ext=ext,
            file_size=len(data), sha256=hashlib.sha256(data).hexdigest(), status=DocStatus.PENDING, risk_score=0)
        audit(db, user.id, "document.upload", "document", doc.id, doc.filename, ip)
        db.commit()
    except Exception:
        db.rollback()
        final.unlink(missing_ok=True)                        # no orphan files
        raise
    return doc


def to_out(doc: Document) -> DocumentOut:
    out = DocumentOut.model_validate(doc)
    run = doc.latest_run
    out.current_stage = run.current_stage if run else None
    from app.workflow.orchestrator import retry_refusal     # lazy: the orchestrator imports this module
    out.can_retry = retry_refusal(doc) is None
    out.attempts = len(doc.runs)
    return out


def to_detail(doc: Document) -> DocumentDetailOut:
    run = doc.latest_run
    base = to_out(doc).model_dump()
    return DocumentDetailOut(**{
        **base, "fields": doc.fields, "extraction_method": doc.extraction_method, "sha256": doc.sha256,
        "text_preview": (doc.extracted_text or "")[:6000], "scores": run.class_scores if run else None,
        "entities": run.entities if run else None, "risk_flags": doc.risk_flags,
        "field_completeness": run.field_completeness if run else None})


def soft_delete(db: Session, actor: User, doc: Document, ip=None):
    if doc.status == DocStatus.UNDER_REVIEW:
        raise Conflict("The agents are still working on this document. Try again in a few seconds.", "busy")
    DocumentRepository(db).soft_delete(doc, actor)
    audit(db, actor.id, "document.delete", "document", doc.id, doc.filename, ip)


def restore(db: Session, actor: User, doc: Document, ip=None):
    DocumentRepository(db).restore(doc)
    audit(db, actor.id, "document.restore", "document", doc.id, doc.filename, ip)


def purge(db: Session, actor: User, doc: Document, ip=None):
    """Permanently remove a document that is already in the trash (row, history and file)."""
    if doc.deleted_at is None:
        raise Conflict("Move the document to the trash before deleting it permanently.", "not_in_trash")
    path, name, doc_id = file_path_of(doc), doc.filename, doc.id
    DocumentRepository(db).delete(doc)
    audit(db, actor.id, "document.purge", "document", doc_id, name, ip)
    db.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.exception("Could not remove file %s after purging document %s", path, doc_id)
