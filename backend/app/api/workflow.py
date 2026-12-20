"""
app/api/workflow.py
/api/workflow/*  pipeline metadata, live feed, review queue, workflow history,
                 human approve / reject (with optimistic version check), sample-file processing.
"""
import random
import shutil
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import RequestMeta, get_current_user, get_permitted_document, request_meta, require_admin, require_reviewer
from app.config import settings
from app.core.errors import Forbidden, NotFound
from app.database.base import utcnow
from app.database.connection import get_db
from app.database.models import DocStatus, Role, User
from app.database.schemas import ApprovalOut, DocumentOut, ReviewIn, WorkflowOut, WorkflowRunOut
from app.ml.predict import get_classifier
from app.repositories.documents import DocumentRepository, WorkflowRepository
from app.repositories.users import UserRepository
from app.services import document_service as svc
from app.services.auth_service import audit
from app.services.policy import get_policy
from app.utils.file_validator import upload_limits
from app.workflow.orchestrator import STAGES, process_document, record_human_decision

router = APIRouter(prefix="/api/workflow", tags=["workflow"])


@router.get("/meta")
def meta(_: User = Depends(get_current_user)):
    p = get_policy()
    return {"stages": [{"key": k, "name": n} for k, n in STAGES], "statuses": list(DocStatus.ALL),
            "model": get_classifier().mode, "allowed_extensions": sorted(upload_limits()[0]),
            "max_upload_mb": upload_limits()[1],
            "sample_files_available": p.sample_data_tools and Path(settings.dataset_dir).is_dir()}


@router.get("/live", response_model=list[DocumentOut])
def live(seconds: int = Query(90, ge=10, le=600), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Documents in progress plus ones finished in the last `seconds` (drives the live pipeline view)."""
    return [svc.to_out(d) for d in DocumentRepository(db).live(user, utcnow() - timedelta(seconds=seconds))]


@router.get("/queue", response_model=list[DocumentOut])
def review_queue(user: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    """Escalated documents this reviewer may decide (their approval level, and for managers their department)."""
    from app.services.access import review_refusal
    return [svc.to_out(d) for d in DocumentRepository(db).review_queue() if review_refusal(user, d) is None]


@router.post("/sample-files", status_code=202)
def process_sample_files(count: int = Query(8, ge=1, le=30), admin: User = Depends(require_admin),
                         meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    """Administrators can push files from DATASET_DIR through the agents (switch on in Settings)."""
    if not get_policy().sample_data_tools:
        raise Forbidden("Sample-file processing is switched off in Settings.", "feature_disabled")
    root = Path(settings.dataset_dir)
    files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in settings.allowed_ext] if root.is_dir() else []
    if not files:
        raise NotFound(f"No sample files found in {root}.")
    users = UserRepository(db)
    owners = users.all(users.search(role=Role.EMPLOYEE, active=True)) or [admin]
    ids = []
    for p in random.sample(files, min(count, len(files))):
        data = p.read_bytes()
        doc = svc.save_upload(db, random.choice(owners), p.name, data, meta.ip)
        ids.append(doc.id)
    audit(db, admin.id, "workflow.sample_files", details=f"{len(ids)} files from {root.name}", ip=meta.ip)
    db.commit()

    def run():
        for i in ids:
            threading.Thread(target=process_document, args=(i,), daemon=True).start()
            time.sleep(1.1)

    threading.Thread(target=run, daemon=True).start()
    return {"queued": len(ids)}


@router.get("/{document_id}", response_model=WorkflowOut)
def workflow_status(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_permitted_document(document_id, db, user, include_deleted=True)
    runs = WorkflowRepository(db).for_document(doc.id)
    return WorkflowOut(document=svc.to_out(doc), runs=[WorkflowRunOut.model_validate(r) for r in runs],
                       approvals=[ApprovalOut.model_validate(a) for a in doc.approvals])


def _review(document_id: int, approve: bool, body: ReviewIn | None, admin: User, meta: RequestMeta, db: Session):
    body = body or ReviewIn(comments=None, version_id=None)
    doc = get_permitted_document(document_id, db, admin)
    record_human_decision(db, doc, admin, approve, (body.comments or "").strip() or None, body.version_id, meta.ip,
                          corrected_type=body.document_type)
    return svc.to_out(doc)


@router.post("/{document_id}/approve", response_model=DocumentOut)
def approve(document_id: int, body: ReviewIn | None = None, admin: User = Depends(require_reviewer),
            meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    return _review(document_id, True, body, admin, meta, db)


@router.post("/{document_id}/reject", response_model=DocumentOut)
def reject(document_id: int, body: ReviewIn | None = None, admin: User = Depends(require_reviewer),
           meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    return _review(document_id, False, body, admin, meta, db)
