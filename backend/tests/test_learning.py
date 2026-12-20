"""
Learning from reviewers, step 1 - the training queue (migration 0004):
  - a type correction in the review dialog fixes the document and queues a 'correction' example
  - an unsure prediction the reviewer kept is queued as a 'confirmation'; a confident one is not queued
  - an example counts only after another admin accepts it (two-person rule); with the rule off a self-accept is
    allowed and audited as self_accepted
  - rejected examples lose their text at once; others lose it after the retention period
  - personal identifiers are masked in the stored text
"""
from datetime import timedelta

import pytest

from app.services.policy import DEFAULTS, Policy
from app.services.training_service import mask
from tests.conftest import INVOICE_TEXT, make_docx, upload

# escalated by the amount rule: subtotal, GST and grand total all changed together so the totals still add up
BIG_INVOICE = (INVOICE_TEXT.replace("Rs. 10,000.00", "Rs. 9,00,000.00").replace("Rs. 900.00", "Rs. 81,000.00")
               .replace("Rs. 11,800.00", "Rs. 10,62,000.00"))


def _db():
    from app.database.connection import SessionLocal
    return SessionLocal()


def _user(db, email):
    from sqlalchemy import select
    from app.database.models import User
    return db.scalar(select(User).where(User.email == email))


def _example(db, document_id):
    from sqlalchemy import select
    from app.database.models import TrainingExample
    return db.scalar(select(TrainingExample).where(TrainingExample.document_id == document_id))


def _escalated(client, headers, text=BIG_INVOICE, name="big.docx"):
    doc = upload(client, headers, name, make_docx(text)).json()["documents"][0]
    assert doc["status"] == "ESCALATED", doc
    return doc


def test_mask_removes_personal_identifiers_but_keeps_gstin():
    t = ("Contact priya.iyer@techcorp.in or +91 98765 43210. PAN ABCDE1234F, Aadhaar 1234 5678 9012, "
         "A/c 50100234567890. Seller GSTIN: 29ABCDE1234F1Z5")
    m = mask(t)
    for secret in ("priya.iyer@techcorp.in", "98765 43210", "ABCDE1234F,", "1234 5678 9012", "50100234567890"):
        assert secret not in m, secret
    assert "29ABCDE1234F1Z5" in m and "[email]" in m and "[phone]" in m


def test_type_correction_fixes_the_document_and_queues_an_example(client, admin, jaya):
    doc = _escalated(client, jaya)
    r = client.post(f"/api/workflow/{doc['id']}/approve", headers=admin,
                    json={"comments": "this is actually the AMC contract", "document_type": "contract"})
    assert r.status_code == 200 and r.json()["document_type"] == "contract"
    with _db() as db:
        ex = _example(db, doc["id"])
        assert (ex.kind, ex.predicted_type, ex.label, ex.status) == ("correction", "invoice", "contract", "pending")
        assert ex.proposed_by.email == "admin@lexora-demo.in" and "Nimbus" in ex.text


def test_unknown_type_is_refused(client, admin, jaya):
    doc = _escalated(client, jaya)
    r = client.post(f"/api/workflow/{doc['id']}/approve", headers=admin, json={"document_type": "receipt"})
    assert r.status_code == 422


def test_confident_prediction_kept_is_not_queued(client, admin, jaya):
    doc = _escalated(client, jaya)                         # escalated by the amount, not by doubt about the type
    assert doc["confidence"] >= DEFAULTS.high_confidence
    client.post(f"/api/workflow/{doc['id']}/reject", headers=admin, json={"comments": "too expensive"})
    with _db() as db:
        assert _example(db, doc["id"]) is None


def test_unsure_prediction_kept_is_a_confirmation_but_a_guess_is_not(client, admin, jaya):
    from app.database.models import Document
    from app.services.training_service import record_from_review
    upload(client, jaya, "inv.docx", make_docx(INVOICE_TEXT))      # so the test does not depend on earlier ones
    with _db() as db:
        admin_user = _user(db, "admin@lexora-demo.in")
        doc = db.query(Document).filter(Document.document_type == "invoice").first()
        doc.confidence = 0.6                                    # medium band: reviewer confirms the guess
        ex = record_from_review(db, doc, admin_user, None, DEFAULTS)
        if ex is not None:                                      # None only if this document already has an example
            assert (ex.kind, ex.label) == ("confirmation", "invoice")
        db.rollback()
        doc = db.query(Document).filter(Document.document_type == "invoice").first()
        doc.confidence = 0.2                                    # below the manual-classification band
        assert record_from_review(db, doc, admin_user, None, DEFAULTS) is None   # kept type is not evidence
        db.rollback()


def test_two_person_rule(client, admin, admin2, jaya):
    from app.core.errors import Forbidden
    from app.services import training_service as ts
    doc = _escalated(client, jaya)
    client.post(f"/api/workflow/{doc['id']}/approve", headers=admin, json={"document_type": "report"})
    with _db() as db:
        ex, proposer, other = _example(db, doc["id"]), _user(db, "admin@lexora-demo.in"), _user(db, "admin2@lexora-demo.in")
        with pytest.raises(Forbidden):
            ts.accept(db, ex.id, proposer, policy=DEFAULTS)
        ts.accept(db, ex.id, other, policy=DEFAULTS)
        db.refresh(ex)
        assert ex.status == "accepted" and ex.decided_by_id == other.id and ex.self_accepted is False


def test_self_accept_when_rule_is_off_is_marked_and_audited(client, admin, jaya):
    from sqlalchemy import select
    from app.database.models import AuditLog
    from app.services import training_service as ts
    doc = _escalated(client, jaya)
    client.post(f"/api/workflow/{doc['id']}/approve", headers=admin, json={"document_type": "email"})
    with _db() as db:
        ex, proposer = _example(db, doc["id"]), _user(db, "admin@lexora-demo.in")
        ts.accept(db, ex.id, proposer, policy=Policy(training_two_person_rule=False))
        db.refresh(ex)
        assert ex.status == "accepted" and ex.self_accepted is True
        actions = db.scalars(select(AuditLog.action).where(AuditLog.entity_type == "training_example",
                                                           AuditLog.entity_id == ex.id)).all()
        assert "training.example.self_accepted" in actions


def test_rejected_example_loses_its_text_and_old_text_is_purged(client, admin, admin2, jaya):
    from app.database.base import utcnow
    from app.services import training_service as ts
    a = _escalated(client, jaya)
    b = _escalated(client, jaya)
    for d in (a, b):
        client.post(f"/api/workflow/{d['id']}/approve", headers=admin, json={"document_type": "leave"})
    with _db() as db:
        other = _user(db, "admin2@lexora-demo.in")
        ts.reject(db, _example(db, a["id"]).id, other)
        ex = _example(db, a["id"])
        assert ex.status == "rejected" and ex.text is None and ex.text_purged_at is not None
        old = _example(db, b["id"])
        old.proposed_at = utcnow() - timedelta(days=DEFAULTS.training_text_retention_days + 1)
        db.commit()
        assert ts.purge_expired(db, DEFAULTS) >= 1
        db.refresh(old)
        assert old.text is None
        with pytest.raises(Exception, match="deleted"):
            ts.accept(db, old.id, other, policy=DEFAULTS)


# ── step 2: retrain -> candidate + gate -> activate -> rollback ─────────────────────────────────
# Each test asks for `client` and `admin` (the app, its database and the admin account) even when it only uses the
# database, so it also passes when run on its own (pytest -k ...), not only after the tests above.
def _passing_copy_of_baseline(db, tag_number=90):
    """A version with real model files (a copy of the baseline) whose gate passed - to test activation itself."""
    import shutil
    from app.database.models import ModelVersion
    from app.ml import registry
    from app.services.model_service import ensure_baseline
    base = ensure_baseline(db)
    tag = registry.new_tag(tag_number)
    d = registry.version_dir(tag)
    d.mkdir(parents=True)
    for f in ("vectorizer.pkl", "classifier.pkl", "model_config.json", "metrics.json"):
        shutil.copy(registry.version_dir(registry.BASELINE) / f, d / f)
    v = ModelVersion(tag=tag, status="candidate", parent_id=base.id, gate_passed=True,
                     report={"example_ids_train": [], "gate": {"passed": True, "checks": []}})
    db.add(v)
    db.commit()
    return v


def test_retrain_makes_a_candidate_with_a_gate_report_and_does_not_change_the_live_model(client, admin):
    from app.ml import registry
    from app.services import model_service as ms
    with _db() as db:
        admin_user = _user(db, "admin@lexora-demo.in")
        live_before = registry.read_pointer()
        v = ms.start_retrain(db, admin_user)                    # PROCESS_SYNC: trained before this returns
        assert v.status in ("candidate", "failed"), v.error
        assert registry.read_pointer() == live_before           # nothing is activated automatically
        rep = v.report
        names = [c["name"] for c in rep["gate"]["checks"]]
        assert any(n.startswith("Test split") for n in names) and any(n.startswith("Hand-made held-out") for n in names)
        assert any(n.startswith("Off-topic probes") for n in names) and any(n.startswith("What changes") for n in names)
        assert set(rep["training_mix"]) <= {"invoice", "contract", "email", "leave", "report"}
        assert rep["examples"]["trained_on"] + rep["examples"]["held_back"] == rep["examples"]["accepted"]
        assert (registry.version_dir(v.tag) / "classifier.pkl").is_file()
        assert str(registry.version_dir(v.tag)).startswith(str(registry.store()))   # DATA_DIR, not app/ml


def test_only_one_training_at_a_time(client, admin):
    from app.core.errors import Conflict
    from app.services import model_service as ms
    with _db() as db:
        v = ms.create_version(db, None)
        with pytest.raises(Conflict):
            ms.create_version(db, None)
        v.status = "error"
        db.commit()


def test_a_failed_start_does_not_block_the_next_retrain(client, admin, monkeypatch):
    """If starting a retrain fails, the version is marked as an error instead of staying 'training' for 30 minutes."""
    from app.services import model_service as ms
    def broken(*a, **kw):
        raise RuntimeError("audit log unavailable")
    monkeypatch.setattr(ms, "audit", broken)
    with _db() as db:
        admin_user = _user(db, "admin@lexora-demo.in")
        with pytest.raises(RuntimeError):
            ms.start_retrain(db, admin_user)
        monkeypatch.undo()
        v = ms.create_version(db, None)                         # not refused with "already being trained"
        v.status = "error"
        db.commit()


def test_activate_and_roll_back(client, admin):
    from app.ml import registry
    from app.ml.predict import _state, active_tag
    from app.services import model_service as ms
    with _db() as db:
        admin_user = _user(db, "admin@lexora-demo.in")
        v = _passing_copy_of_baseline(db)
        ms.activate(db, v.id, admin_user)
        assert registry.read_pointer() == v.tag and v.status == "active"
        _state["checked"] = 0.0                                 # skip the 5-second re-check delay
        assert active_tag() == v.tag
        base = ms.ensure_baseline(db)
        ms.activate(db, base.id, admin_user)                    # rollback
        db.refresh(v)
        assert registry.read_pointer() == registry.BASELINE and v.status == "retired"
        from sqlalchemy import select
        from app.database.models import AuditLog
        actions = db.scalars(select(AuditLog.action).where(AuditLog.entity_type == "model_version")).all()
        assert "model.activate" in actions and "model.rollback" in actions


def test_a_version_that_failed_its_gate_cannot_be_activated(client, admin):
    from app.core.errors import Conflict
    from app.ml import registry
    from app.services import model_service as ms
    with _db() as db:
        admin_user = _user(db, "admin@lexora-demo.in")
        v = _passing_copy_of_baseline(db, 91)
        v.status, v.gate_passed = "failed", False
        db.commit()
        with pytest.raises(Conflict, match="did not pass"):
            ms.activate(db, v.id, admin_user)
        assert registry.read_pointer() == registry.BASELINE


# ── step 3: the API (administrators only) ───────────────────────────────────────────────────────
def test_model_api_is_for_administrators_only(client, jaya):
    for method, url in (("get", "/api/model/status"), ("get", "/api/model/examples"), ("get", "/api/model/versions"),
                        ("post", "/api/model/retrain"), ("post", "/api/model/versions/1/activate")):
        assert getattr(client, method)(url, headers=jaya).status_code == 403, url


def test_queue_through_the_api(client, admin, admin2, jaya):
    doc = _escalated(client, jaya, BIG_INVOICE.replace("Bill To:", "Contact: accounts@nimbus.in\nBill To:"))
    client.post(f"/api/workflow/{doc['id']}/approve", headers=admin, json={"document_type": "contract"})
    pending = client.get("/api/model/examples?status=pending", headers=admin).json()
    ex = next(e for e in pending if e["document_id"] == doc["id"])
    assert ex["label"] == "contract" and ex["predicted_type"] == "invoice" and ex["proposed_by_name"] == "Dr. M. Priya"
    assert "accounts@nimbus.in" not in ex["text_preview"] and "[email]" in ex["text_preview"]
    r = client.post(f"/api/model/examples/{ex['id']}/accept", headers=admin)          # the proposer
    assert r.status_code == 403 and r.json()["code"] == "two_person_rule"
    r = client.post(f"/api/model/examples/{ex['id']}/accept", headers=admin2)
    assert r.status_code == 200 and r.json()["status"] == "accepted" and r.json()["decided_by_name"] == "K Second Admin"
    assert client.post(f"/api/model/examples/{ex['id']}/reject", headers=admin2).status_code == 409   # decided


def test_bulk_accept_skips_own_proposals_and_reports_why(client, admin, admin2, jaya):
    a, b = _escalated(client, jaya), _escalated(client, jaya)
    client.post(f"/api/workflow/{a['id']}/approve", headers=admin, json={"document_type": "report"})
    client.post(f"/api/workflow/{b['id']}/approve", headers=admin2, json={"document_type": "report"})
    ids = [e["id"] for e in client.get("/api/model/examples?status=pending", headers=admin).json()
           if e["document_id"] in (a["id"], b["id"])]
    r = client.post("/api/model/examples/accept", headers=admin, json={"ids": ids}).json()
    assert len(r["accepted"]) == 1 and len(r["skipped"]) == 1 and "two-person" in r["skipped"][0]["reason"]


def test_status_versions_retrain_and_activation_rules(client, admin):
    st = client.get("/api/model/status", headers=admin).json()
    assert st["live"]["is_live"] and st["two_person_rule"] is True and "pending" in st["queue"]
    v = client.post("/api/model/retrain", headers=admin)
    assert v.status_code == 202 and v.json()["status"] in ("candidate", "failed")
    assert v.json()["report"]["gate"]["checks"] and not v.json()["is_live"]
    tags = [x["tag"] for x in client.get("/api/model/versions", headers=admin).json()]
    assert "v0-baseline" in tags and v.json()["tag"] in tags
    if v.json()["status"] == "failed":
        r = client.post(f"/api/model/versions/{v.json()['id']}/activate", headers=admin)
        assert r.status_code == 409 and r.json()["code"] == "gate_not_passed"
    else:
        r = client.post(f"/api/model/versions/{v.json()['id']}/activate", headers=admin)
        assert r.status_code == 200 and r.json()["is_live"]
        base = next(x for x in client.get("/api/model/versions", headers=admin).json() if x["tag"] == "v0-baseline")
        r = client.post(f"/api/model/versions/{base['id']}/activate", headers=admin)       # roll back
        assert r.status_code == 200 and r.json()["is_live"]
    assert client.post("/api/model/versions/999999/activate", headers=admin).status_code == 404

# ── adversarial: a flood of wrong labels must not reach the live model ───────────────────────────
def test_poisoning_flood_fails_the_gate_and_cannot_be_activated(client, admin, admin2, jaya):
    """150 invoices accepted as "email" (e.g. one careless or hostile admin pair). Checked in simulation with
    3 random seeds at 60 and 150 examples: the gate failed every time, mostly on the hand-made development set."""
    import random
    import uuid
    from app.core.errors import Conflict
    from app.database.models import Document, DocStatus, TrainingExample
    from app.ml import registry
    from app.ml.augment import augment
    from app.ml.train_model import load_base, split_base
    from app.services import model_service as ms
    texts, labels, _ = load_base()
    idx_tr, _ = split_base(labels)
    rng = random.Random(1)
    invoices = [i for i in idx_tr if labels[i] == "invoice"]
    rng.shuffle(invoices)
    with _db() as db:
        owner, a1, a2 = _user(db, "jaya@lexora-demo.in"), _user(db, "admin@lexora-demo.in"), _user(db, "admin2@lexora-demo.in")
        ids = []
        for i in invoices[:150]:
            doc = Document(user_id=owner.id, filename=f"poison-{uuid.uuid4().hex[:8]}.docx", storage_key=uuid.uuid4().hex,
                           file_ext=".docx", file_size=0, sha256=uuid.uuid4().hex * 2, status=DocStatus.APPROVED,
                           document_type="email", confidence=0.99, extracted_text=texts[i])
            db.add(doc)
            db.flush()
            ex = TrainingExample(document_id=doc.id, kind="correction", predicted_type="invoice", label="email",
                                 model_confidence=0.99, text=augment(texts[i], rng), status="accepted",
                                 proposed_by_id=a1.id, decided_by_id=a2.id)
            db.add(ex)
            db.flush()
            ids.append(ex.id)
        db.commit()
        live_before = registry.read_pointer()
        try:
            v = ms.start_retrain(db, a1)
            assert v.status == "failed" and v.gate_passed is False, v.report["gate"]
            failed = [c["name"] for c in v.report["gate"]["checks"] if c["passed"] is False]
            assert any(n.startswith("Hand-made") for n in failed), failed
            assert v.report["training_mix"]["email"]["capped"] is True                 # the 25% cap was applied
            assert len(v.report["contradicting_examples"]) >= 50 and v.report["warnings"]   # flagged for a second look
            with pytest.raises(Conflict, match="did not pass"):
                ms.activate(db, v.id, a2)
            assert registry.read_pointer() == live_before                              # live model untouched
        finally:                                                                       # keep later retrains clean
            for ex in db.query(TrainingExample).filter(TrainingExample.id.in_(ids)):
                ex.status, ex.text = "rejected", None
            db.commit()
