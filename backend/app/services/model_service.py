"""
app/services/model_service.py
Model versions: start a retrain, activate a version that passed its gate, roll back.

    accepted examples -> [Retrain] -> separate process (app/ml/retrain.py) -> candidate + gate report
                      -> admin reads the report -> [Activate]  (refused unless the gate passed)
                      -> any earlier version that passed can be re-activated (rollback); v0-baseline always can
Nothing is swapped automatically, and the live model never changes while a candidate is being trained.
"""
import logging
import subprocess
import sys
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR, settings
from app.core.errors import Conflict, NotFound
from app.database.base import utcnow
from app.database.models import ModelVersion, TrainingExample, User
from app.ml import registry
from app.services.auth_service import audit

log = logging.getLogger(__name__)
STALE_TRAINING = timedelta(minutes=30)


def ensure_baseline(db: Session) -> ModelVersion:
    """Row for the model shipped in app/ml, so it appears in the history and can always be rolled back to."""
    v = db.scalar(select(ModelVersion).where(ModelVersion.tag == registry.BASELINE))
    if v is None:
        from app.ml.predict import DocumentClassifier
        metrics = DocumentClassifier(registry.version_dir(registry.BASELINE)).metrics()
        serving = registry.read_pointer() == registry.BASELINE
        v = ModelVersion(tag=registry.BASELINE, status="active" if serving else "retired", gate_passed=True,
                         finished_at=utcnow(), activated_at=utcnow() if serving else None,
                         report={"note": "Model shipped with the application (app/ml).", "test_metrics": metrics})
        db.add(v)
        db.commit()
    return v


def active_version(db: Session) -> ModelVersion:
    ensure_baseline(db)
    tag = registry.read_pointer()
    return db.scalar(select(ModelVersion).where(ModelVersion.tag == tag)) or ensure_baseline(db)


def _mark_stale(db: Session) -> None:
    db.execute(update(ModelVersion)
               .where(ModelVersion.status == "training", ModelVersion.created_at < utcnow() - STALE_TRAINING)
               .values(status="error", error="Training did not finish within 30 minutes (process stopped?).",
                       finished_at=utcnow()))
    db.commit()


def create_version(db: Session, user: User | None) -> ModelVersion:
    """A version row in 'training' state. Refused while another training is running."""
    parent = active_version(db)
    _mark_stale(db)
    if db.scalar(select(ModelVersion.id).where(ModelVersion.status == "training")):
        raise Conflict("A model is already being trained. Wait for it to finish.", "training_running")
    n = (db.scalar(select(func.count(ModelVersion.id)).where(ModelVersion.tag != registry.BASELINE)) or 0) + 1
    v = ModelVersion(tag=registry.new_tag(n), status="training", parent_id=parent.id,
                     created_by_id=user.id if user else None)
    db.add(v)
    db.commit()
    return v


def start_retrain(db: Session, admin: User, ip: str | None = None) -> ModelVersion:
    """Create the version and train it in a separate process (the web server keeps answering)."""
    v = create_version(db, admin)
    try:
        audit(db, admin.id, "model.retrain", "model_version", v.id, v.tag, ip)
        db.commit()
        if settings.process_sync:                     # tests: in this process, finished on return
            from app.ml.retrain import run
            run(v.id)
            db.refresh(v)
            return v
        with open(registry.store() / f"{v.tag}.log", "ab") as logfile:
            subprocess.Popen([sys.executable, "-m", "app.ml.retrain", "--version-id", str(v.id)], cwd=BACKEND_DIR,
                             stdout=logfile, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, close_fds=True,
                             start_new_session=sys.platform != "win32")
    except Exception as e:
        # never leave a version stuck in "training": that would block every Retrain for 30 minutes
        db.rollback()
        v = db.get(ModelVersion, v.id)
        if v.status == "training":
            v.status, v.error, v.finished_at = "error", f"Could not start training: {type(e).__name__}: {e}", utcnow()
            db.commit()
        if not isinstance(e, OSError):
            raise
    return v


def get(db: Session, version_id: int) -> ModelVersion:
    v = db.get(ModelVersion, version_id)
    if v is None:
        raise NotFound("Model version not found.")
    return v


def list_versions(db: Session) -> list[ModelVersion]:
    ensure_baseline(db)
    _mark_stale(db)
    return list(db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc(), ModelVersion.id.desc())).unique())


def activate(db: Session, version_id: int, admin: User, ip: str | None = None) -> ModelVersion:
    """Serve this version. Only versions whose gate passed; an older one than the current is a rollback."""
    v = get(db, version_id)
    current = active_version(db)
    if v.id == current.id:
        raise Conflict(f"{v.tag} is already the live model.", "already_active")
    if v.status in ("training", "error") or v.gate_passed is not True:
        raise Conflict(f"{v.tag} did not pass its checks and cannot be activated.", "gate_not_passed")
    rollback = v.created_at < current.created_at
    registry.write_pointer(v.tag)                      # workers pick it up within a few seconds
    try:
        current.status = "retired"
        v.status, v.activated_at, v.activated_by_id = "active", utcnow(), admin.id
        ids = (v.report or {}).get("example_ids_train") or []
        if ids:
            db.execute(update(TrainingExample).where(TrainingExample.id.in_(ids)).values(used_in_version_id=v.id))
        audit(db, admin.id, "model.rollback" if rollback else "model.activate", "model_version", v.id,
              f"{current.tag} -> {v.tag}", ip)
        db.commit()
    except Exception:
        db.rollback()
        registry.write_pointer(current.tag)            # keep the pointer and the database in step
        raise
    return v
