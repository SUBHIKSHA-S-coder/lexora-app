"""
app/services/training_service.py
The training queue: reviewers' views of a document's type, waiting for an admin.

Where examples come from (only the document TYPE is learnt - approve/reject come from policy rules):
  - correction   : the reviewer changed the type in the review dialog
  - confirmation : the classifier was unsure (medium band, e.g. 45-75%) and the reviewer kept its type
Safeguards:
  - an example is used for training only after an admin accepts it; with the two-person rule (default) that admin
    must be someone other than the proposer. With the rule off, a self-accept is allowed and audited as such.
  - the stored text is masked (e-mail addresses, phone numbers, PAN, Aadhaar, long account numbers), deleted when the
    example is rejected, and deleted after the retention period (Settings -> Policy). Deleting the document deletes
    its example.
"""
import re
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.database.base import utcnow
from app.database.models import LABEL_TYPES, Document, TrainingExample, User
from app.services.auth_service import audit
from app.services.policy import Policy, get_policy

MASKS = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[pan]"),                                  # PAN (not inside a GSTIN)
    (re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b"), "[aadhaar]"),
    (re.compile(r"(?<![\w/-])(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}\b"), "[phone]"),     # Indian mobile numbers
    (re.compile(r"(?<![\w/-])\d{9,18}\b"), "[number]"),                                # account / card-like numbers
]


def mask(text: str) -> str:
    """Remove personal identifiers that do not help to recognise the document type."""
    for pat, repl in MASKS:
        text = pat.sub(repl, text)
    return text


def record_from_review(db: Session, doc: Document, reviewer: User, corrected_type: str | None,
                       policy: Policy | None = None) -> TrainingExample | None:
    """Called when a reviewer decides an escalated document. Returns the queued example, if any."""
    P = policy or get_policy()
    predicted = doc.document_type
    if corrected_type is not None and corrected_type not in LABEL_TYPES:
        raise ValidationFailed(f"Unknown document type '{corrected_type}'.", "invalid_type")
    if corrected_type and corrected_type != predicted:
        kind, label = "correction", corrected_type
        from app.agents.classification_agent import sub_type
        doc.document_type, doc.sub_type = corrected_type, sub_type(corrected_type, doc.extracted_text or "")
        audit(db, reviewer.id, "document.type_corrected", "document", doc.id, f"{predicted} -> {corrected_type}")
    elif predicted in LABEL_TYPES and doc.confidence is not None and P.low_confidence <= doc.confidence < P.high_confidence:
        kind, label = "confirmation", predicted         # medium band only: below it the type was a guess, and keeping
                                                         # the dropdown's default is not evidence that it is right
    else:
        return None                                    # a confident prediction nobody disputed teaches nothing new
    if not (doc.extracted_text or "").strip():
        return None
    if db.scalar(select(TrainingExample.id).where(TrainingExample.document_id == doc.id)):
        return None
    ex = TrainingExample(document_id=doc.id, kind=kind, predicted_type=predicted, label=label,
                         model_confidence=doc.confidence, text=mask(doc.extracted_text), status="pending",
                         proposed_by_id=reviewer.id)
    db.add(ex)
    return ex


def list_examples(db: Session, status: str | None = None, limit: int = 200) -> list[TrainingExample]:
    q = select(TrainingExample).order_by(TrainingExample.proposed_at.desc()).limit(limit)
    if status:
        q = q.where(TrainingExample.status == status)
    return list(db.scalars(q).unique())


def _get_pending(db: Session, example_id: int) -> TrainingExample:
    ex = db.get(TrainingExample, example_id)
    if ex is None:
        raise NotFound("Training example not found.")
    if ex.status != "pending":
        raise Conflict(f"This example is already {ex.status}.", "already_decided")
    return ex


def accept(db: Session, example_id: int, admin: User, ip: str | None = None, policy: Policy | None = None,
           commit: bool = True) -> TrainingExample:
    P = policy or get_policy()
    ex = _get_pending(db, example_id)
    if ex.text is None:
        raise Conflict("The text of this example was deleted (retention period); it cannot be used.", "text_purged")
    own = ex.proposed_by_id == admin.id
    if own and P.training_two_person_rule:
        raise Forbidden("Another administrator must accept an example you proposed (two-person rule). "
                        "It can be switched off in Settings -> Policy for a single-admin setup.", "two_person_rule")
    ex.status, ex.decided_by, ex.decided_at, ex.self_accepted = "accepted", admin, utcnow(), own
    audit(db, admin.id, "training.example.self_accepted" if own else "training.example.accepted", "training_example",
          ex.id, f"{ex.kind}: {ex.label} (document #{ex.document_id})", ip)
    if commit:
        db.commit()
    return ex


def reject(db: Session, example_id: int, admin: User, ip: str | None = None) -> TrainingExample:
    ex = _get_pending(db, example_id)
    ex.status, ex.decided_by, ex.decided_at = "rejected", admin, utcnow()
    ex.text, ex.text_purged_at = None, utcnow()        # not needed any more
    audit(db, admin.id, "training.example.rejected", "training_example", ex.id, f"{ex.kind}: {ex.label}", ip)
    db.commit()
    return ex


def accept_many(db: Session, ids: list[int], admin: User, ip: str | None = None) -> dict:
    """Accepts what it can; reports the rest (e.g. own proposals under the two-person rule)."""
    P, done, skipped = get_policy(), [], []
    for i in ids:
        try:
            accept(db, i, admin, ip, P, commit=False)
            done.append(i)
        except (Forbidden, Conflict, NotFound) as e:
            skipped.append({"id": i, "reason": e.message})
    db.commit()
    return {"accepted": done, "skipped": skipped}


def purge_expired(db: Session, policy: Policy | None = None) -> int:
    """Delete the text of examples older than the retention period. Returns how many were purged."""
    P = policy or get_policy()
    cutoff = utcnow() - timedelta(days=P.training_text_retention_days)
    res = db.execute(update(TrainingExample)
                     .where(TrainingExample.text.is_not(None), TrainingExample.proposed_at < cutoff)
                     .values(text=None, text_purged_at=utcnow()))
    db.commit()
    return res.rowcount or 0


def counts(db: Session) -> dict:
    rows = db.execute(select(TrainingExample.status, TrainingExample.label, TrainingExample.text.is_not(None))).all()
    out = {"pending": 0, "accepted": 0, "rejected": 0, "usable_by_type": {t: 0 for t in LABEL_TYPES}}
    for status, label, has_text in rows:
        out[status] += 1
        if status == "accepted" and has_text:
            out["usable_by_type"][label] += 1
    return out