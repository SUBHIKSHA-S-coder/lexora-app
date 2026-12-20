"""
app/api/documents.py
/api/documents/*  upload, paginated search, details, original file, trash (soft delete),
                  restore, permanent purge and bulk actions.
"""
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import RequestMeta, get_current_user, get_permitted_document, request_meta, require_admin
from app.config import settings
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.database.connection import get_db
from app.database.models import DocStatus, User, is_admin
from app.database.schemas import BulkIdsIn, DocumentDetailOut, DocumentOut
from app.repositories.documents import DocumentRepository
from app.services import document_service as svc
from app.utils.file_validator import FileValidationError
from app.workflow.orchestrator import process_document, retry_document

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _day(d: date | None, end=False):
    """Start of the day (UTC); for an end date, the start of the next day (the filter is exclusive)."""
    if d is None:
        return None
    return datetime.combine(d + timedelta(days=1) if end else d, time.min, tzinfo=timezone.utc)


@router.post("/upload", status_code=202)
async def upload(background: BackgroundTasks, files: list[UploadFile] = File(...), user: User = Depends(get_current_user),
                 meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    """Accept up to 20 files; each valid one is stored and starts its own workflow run."""
    if len(files) > 20:
        raise ValidationFailed("Upload at most 20 files at a time.")
    accepted, errors = [], []
    for f in files:
        data = await f.read(settings.max_upload_mb * 1024 * 1024 + 1)
        try:
            doc = svc.save_upload(db, user, f.filename or "", data, meta.ip)
        except FileValidationError as e:
            errors.append({"filename": f.filename, "error": str(e)})
            continue
        if settings.process_sync:
            process_document(doc.id)
            db.expire_all()
        else:
            background.add_task(process_document, doc.id)
        accepted.append(svc.to_out(DocumentRepository(db).get_or_404(doc.id)))
    if not accepted and errors:
        raise ValidationFailed(errors[0]["error"], "invalid_file")
    return {"documents": accepted, "errors": errors}


@router.get("")
def search_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db),
                     status: str | None = Query(None, pattern="^(PENDING|UNDER_REVIEW|APPROVED|REJECTED|ESCALATED)$"),
                     type: str | None = Query(None, pattern="^(invoice|contract|email|leave|report|unknown)$"),
                     q: str | None = Query(None, max_length=100), owner_id: int | None = None,
                     date_from: date | None = None, date_to: date | None = None, min_risk: int | None = Query(None, ge=0, le=100),
                     deleted: bool = False, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
                     sort: str | None = Query(None, max_length=30)):
    if deleted and not is_admin(user):
        deleted = False
    repo = DocumentRepository(db)
    stmt = repo.search(user, status=status, doc_type=type, q=q, owner_id=owner_id, date_from=_day(date_from),
                       date_to=_day(date_to, end=True), deleted=deleted, min_risk=min_risk)
    pg = repo.paginate(stmt, page, page_size, sort)
    return {"items": [svc.to_out(d) for d in pg.items], "total": pg.total, "page": pg.page,
            "page_size": pg.page_size, "pages": pg.pages}


@router.post("/bulk/delete")
def bulk_delete(body: BulkIdsIn, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                db: Session = Depends(get_db)):
    done, skipped = [], []
    for i in body.ids:
        doc = DocumentRepository(db).get(i)
        if doc is None or doc.deleted_at is not None or doc.status == DocStatus.UNDER_REVIEW:
            skipped.append(i)
            continue
        svc.soft_delete(db, admin, doc, meta.ip)
        done.append(i)
    db.commit()
    return {"deleted": done, "skipped": skipped}


@router.get("/{document_id}", response_model=DocumentDetailOut)
def get_document(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.to_detail(get_permitted_document(document_id, db, user, include_deleted=True))


@router.get("/{document_id}/file")
def get_file(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_permitted_document(document_id, db, user)
    path = svc.file_path_of(doc)
    if not path.exists():
        raise NotFound("The original file is no longer stored.")
    return FileResponse(path, filename=doc.filename)


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: int, user: User = Depends(get_current_user), meta: RequestMeta = Depends(request_meta),
                    db: Session = Depends(get_db)):
    """Move to the trash. Owners may delete their own documents; admins any."""
    svc.soft_delete(db, user, get_permitted_document(document_id, db, user), meta.ip)
    db.commit()


@router.post("/{document_id}/retry", response_model=DocumentOut, status_code=202)
def retry(document_id: int, background: BackgroundTasks, user: User = Depends(get_current_user),
          meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    """Send a failed or stuck document through the agents again. The same document gets a new run (attempt);
    no second document, approval or notification is created for the earlier attempt. Owner or admin only."""
    doc = get_permitted_document(document_id, db, user)
    if doc.user_id != user.id and not is_admin(user):
        raise Forbidden("Only the person who uploaded it or an administrator can retry it.", "not_owner")
    retry_document(db, doc, user, meta.ip)
    if settings.process_sync:
        process_document(doc.id)
        db.expire_all()
    else:
        background.add_task(process_document, doc.id)
    return svc.to_out(DocumentRepository(db).get_or_404(doc.id))


@router.post("/{document_id}/restore", response_model=DocumentOut)
def restore_document(document_id: int, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                     db: Session = Depends(get_db)):
    doc = get_permitted_document(document_id, db, admin, include_deleted=True)
    svc.restore(db, admin, doc, meta.ip)
    db.commit()
    return svc.to_out(doc)


@router.delete("/{document_id}/purge", status_code=204)
def purge_document(document_id: int, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                   db: Session = Depends(get_db)):
    svc.purge(db, admin, get_permitted_document(document_id, db, admin, include_deleted=True), meta.ip)
