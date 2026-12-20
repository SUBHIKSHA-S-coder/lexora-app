"""
app/api/model.py
/api/model/*  learning from reviewers (administrators only):
  training queue (accept / reject / accept many), retrain, versions with their gate report, activate, roll back.
No endpoint accepts a file or a path: model files are written only by the retrain process (app/ml/registry.py).
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import RequestMeta, request_meta, require_admin
from app.database.connection import get_db
from app.database.models import ModelVersion, TrainingExample, User
from app.database.schemas import AcceptManyOut, BulkIdsIn, ModelStatusOut, ModelVersionOut, TrainingExampleOut
from app.ml import registry
from app.ml.predict import get_classifier
from app.services import model_service, training_service
from app.services.policy import get_policy

router = APIRouter(prefix="/api/model", tags=["model"])
PREVIEW_CHARS = 600


def example_out(e: TrainingExample) -> TrainingExampleOut:
    doc = e.document
    return TrainingExampleOut(
        id=e.id, document_id=e.document_id, document_reference=doc.reference if doc else None,
        document_filename=doc.filename if doc else None, kind=e.kind, predicted_type=e.predicted_type, label=e.label,
        model_confidence=e.model_confidence, status=e.status, proposed_by_id=e.proposed_by_id,
        proposed_by_name=e.proposed_by.name if e.proposed_by else None, proposed_at=e.proposed_at,
        decided_by_name=e.decided_by.name if e.decided_by else None, decided_at=e.decided_at,
        self_accepted=e.self_accepted, used_in_version_id=e.used_in_version_id, has_text=e.text is not None,
        text_preview=(" ".join(e.text.split())[:PREVIEW_CHARS] if e.text else None))


def version_out(v: ModelVersion, live_tag: str | None = None) -> ModelVersionOut:
    return ModelVersionOut(
        id=v.id, tag=v.tag, status=v.status, parent_id=v.parent_id,
        created_by_name=v.created_by.name if v.created_by else None, created_at=v.created_at,
        finished_at=v.finished_at, activated_at=v.activated_at,
        activated_by_name=v.activated_by.name if v.activated_by else None, gate_passed=v.gate_passed,
        report=v.report, error=v.error, is_live=v.tag == (live_tag or registry.read_pointer()))


@router.get("/status", response_model=ModelStatusOut)
def status(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    live = model_service.active_version(db)
    training = next((v for v in model_service.list_versions(db) if v.status == "training"), None)
    p = get_policy()
    return ModelStatusOut(live=version_out(live, live.tag), mode=get_classifier().mode,
                          queue=training_service.counts(db),
                          training=version_out(training, live.tag) if training else None,
                          two_person_rule=p.training_two_person_rule, retention_days=p.training_text_retention_days)


@router.get("/examples", response_model=list[TrainingExampleOut])
def examples(status: str | None = Query(None, pattern="^(pending|accepted|rejected)$"),
             _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [example_out(e) for e in training_service.list_examples(db, status)]


@router.post("/examples/{example_id}/accept", response_model=TrainingExampleOut)
def accept(example_id: int, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
           db: Session = Depends(get_db)):
    return example_out(training_service.accept(db, example_id, admin, meta.ip))


@router.post("/examples/{example_id}/reject", response_model=TrainingExampleOut)
def reject(example_id: int, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
           db: Session = Depends(get_db)):
    return example_out(training_service.reject(db, example_id, admin, meta.ip))


@router.post("/examples/accept", response_model=AcceptManyOut)
def accept_many(body: BulkIdsIn, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                db: Session = Depends(get_db)):
    return training_service.accept_many(db, body.ids, admin, meta.ip)


@router.get("/versions", response_model=list[ModelVersionOut])
def versions(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    live = registry.read_pointer()
    return [version_out(v, live) for v in model_service.list_versions(db)]


@router.get("/versions/{version_id}", response_model=ModelVersionOut)
def version(version_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return version_out(model_service.get(db, version_id))


@router.post("/retrain", response_model=ModelVersionOut, status_code=202)
def retrain(admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
            db: Session = Depends(get_db)):
    """Starts training in a separate process and returns at once; poll /versions/{id} until it is not 'training'."""
    return version_out(model_service.start_retrain(db, admin, meta.ip))


@router.post("/versions/{version_id}/activate", response_model=ModelVersionOut)
def activate(version_id: int, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
             db: Session = Depends(get_db)):
    """Make this version live (also used to roll back). Refused unless its gate passed."""
    return version_out(model_service.activate(db, version_id, admin, meta.ip))
