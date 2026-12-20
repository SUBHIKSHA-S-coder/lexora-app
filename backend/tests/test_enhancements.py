"""
Tests for the dashboard / assistant / speed / settings enhancement:
approver roles and levels, approval rules (saved, validated, applied, turned off, reset), settings history,
automatic-decision switches, upload settings, safe retry, administrator account recovery, assistant intents.

Each test that changes the policy or the rules puts the defaults back (the `defaults` fixture), so the other
test files keep seeing the shipped behaviour.
"""
import itertools

import pytest

from tests.conftest import EMP_PASSWORD, login, make_docx, upload

_numbers = itertools.count(41001)


def invoice(total_before_tax: float) -> bytes:
    """A consistent invoice (18% GST) with a fresh number, so it is never a duplicate of another upload."""
    n = next(_numbers)
    sub = total_before_tax
    tax = round(sub * 0.09, 2)
    grand = round(sub + 2 * tax, 2)
    money = lambda x: f"Rs. {x:,.2f}"  # noqa: E731
    text = f"""TAX INVOICE
INV-2025-{n}
Invoice No: INV-2025-{n}
Invoice Date: 05/03/2025
Due Date: 04/04/2025
PO Number: PO-{n}
Payment Terms: Net 30 days
Seller: Nimbus Systems Pvt Ltd
Seller GSTIN: 29ABCDE1234F1Z5
Bill To: TechCorp India Pvt Ltd
LINE ITEMS
1  Laptop - 14in i5 16GB  8471  1  {money(sub)}  {money(sub)}
TAX SUMMARY
Sub Total  {money(sub)}
CGST @ 9%  {money(tax)}
SGST @ 9%  {money(tax)}
Grand Total  {money(grand)}
Please quote INV-2025-{n} in all payment correspondence.
For Nimbus Systems Pvt Ltd - Authorised Signatory"""
    return make_docx(text)


def send(client, who, total):
    r = upload(client, who, "invoice.docx", invoice(total))
    assert r.status_code == 202, r.text
    return r.json()["documents"][0]


@pytest.fixture
def defaults(client, admin):
    yield
    assert client.post("/api/settings/policy/reset", headers=admin).status_code == 200
    assert client.post("/api/settings/rules/reset", headers=admin).status_code == 200


@pytest.fixture(scope="module")
def manager(client, admin, employees):
    """A Finance manager (Jaya, the uploader in these tests, is in Finance)."""
    r = client.post("/api/users", headers=admin, json={"name": "Karthik Selvam", "email": "karthik@lexora-demo.in",
                                                        "password": EMP_PASSWORD, "department": "Finance",
                                                        "role": "manager"})
    assert r.status_code in (201, 409), r.text
    return login(client, "karthik@lexora-demo.in", EMP_PASSWORD, "admin")


@pytest.fixture(scope="module")
def senior(client):
    """Created the way the README says: on the server console (an administrator cannot grant this role)."""
    from app.database.connection import session_scope
    from app.repositories.users import UserRepository
    from app.services.auth_service import create_user
    with session_scope() as db:
        if UserRepository(db).by_email("senior@lexora-demo.in") is None:
            create_user(db, name="Lakshmi N", email="senior@lexora-demo.in", password="Senior@12345",
                        role="senior_admin", department="Administration")
    return login(client, "senior@lexora-demo.in", "Senior@12345", "admin")


def set_policy(client, admin, **changes):
    r = client.put("/api/settings/policy", headers=admin, json=changes)
    assert r.status_code == 200, r.text
    return r.json()


# ── 1-3: roles and approval levels ──────────────────────────────────────────
def test_a_level_nobody_holds_cannot_be_required(client, admin):
    from app.database.connection import session_scope
    from app.services import rules_service
    with session_scope() as db:
        if rules_service.holders(db, "senior_admin"):
            pytest.skip("a senior administrator already exists in this test database")
    r = client.put("/api/settings/policy", headers=admin, json={"default_review_role": "senior_admin"})
    assert r.status_code == 422 and r.json()["code"] == "no_approver"


def test_amount_band_sends_the_invoice_to_a_manager_who_can_approve_it(client, admin, jaya, manager, senior, defaults):
    client.get("/api/settings/rules", headers=admin)                   # seeds the example rules
    set_policy(client, admin, amount_tiers_enabled=True)
    doc = send(client, jaya, 20000)                                    # Rs 23,600: the Rs 10,000-50,000 band
    assert doc["status"] == "ESCALATED" and doc["required_role"] == "manager", doc["decision_reasons"]
    assert any("amount band" in r for r in doc["decision_reasons"])
    assert doc["id"] in [d["id"] for d in client.get("/api/workflow/queue", headers=manager).json()]
    r = client.post(f"/api/workflow/{doc['id']}/approve", headers=manager, json={"comments": "Within budget"})
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"


def test_small_amounts_still_follow_the_business_rules(client, admin, jaya, manager, senior, defaults):
    client.get("/api/settings/rules", headers=admin)
    set_policy(client, admin, amount_tiers_enabled=True)
    assert send(client, jaya, 5000)["status"] == "APPROVED"            # Rs 5,900: the automatic band


def test_levels_are_enforced_on_approval(client, admin, jaya, manager, senior, defaults):
    client.get("/api/settings/rules", headers=admin)
    set_policy(client, admin, amount_tiers_enabled=True)
    doc = send(client, jaya, 100000)                                   # Rs 1,18,000: senior administrator band
    assert doc["required_role"] == "senior_admin"
    for who in (manager, admin):                                       # neither may decide it
        r = client.post(f"/api/workflow/{doc['id']}/approve", headers=who, json={})
        assert r.status_code == 403 and r.json()["code"] == "approval_level", r.text
        assert doc["id"] not in [d["id"] for d in client.get("/api/workflow/queue", headers=who).json()]
    r = client.post(f"/api/workflow/{doc['id']}/reject", headers=senior, json={"comments": "Not budgeted"})
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"


def test_manager_scope_and_no_self_approval(client, admin, manager, senior, subhiksha, defaults):
    client.get("/api/settings/rules", headers=admin)
    set_policy(client, admin, amount_tiers_enabled=True)
    own = send(client, manager, 20000)                                 # the manager's own manager-level invoice
    r = client.post(f"/api/workflow/{own['id']}/approve", headers=manager, json={})
    assert r.status_code == 403
    other_dept = send(client, subhiksha, 20000)                        # Human Resources, not the manager's
    assert client.get(f"/api/documents/{other_dept['id']}", headers=manager).status_code in (403, 404)
    assert client.get("/api/users", headers=manager).status_code == 403   # managers do not administer


def test_only_a_senior_administrator_grants_the_senior_role(client, admin, senior):
    body = {"name": "X Y", "email": "x.senior@lexora-demo.in", "password": "Strong@12345", "role": "senior_admin"}
    assert client.post("/api/users", headers=admin, json=body).status_code == 403
    assert client.post("/api/users", headers=senior, json=body).status_code == 201


# ── 4-7: rules saved, validated, applied, turned off ────────────────────────
def test_rules_are_validated_before_saving(client, admin, defaults):
    bad = {"name": "Broken", "min_amount": 5000, "max_amount": 1000, "auto_approve": False, "required_role": "manager"}
    assert client.post("/api/settings/rules/tiers", headers=admin, json=bad).status_code == 422
    unknown = {"name": "x", "partner_code": "ABC123", "colour": "red"}
    assert client.post("/api/settings/rules/partners", headers=admin, json=unknown).status_code == 422


def test_partner_rule_is_applied_and_can_be_turned_off(client, admin, jaya, defaults):
    rule = {"name": "Nimbus Systems", "partner_code": "29ABCDE1234F1Z5", "max_auto_amount": 1000,
            "required_role": "admin", "doc_types": ["invoice"], "enabled": True}
    r = client.post("/api/settings/rules/partners", headers=admin, json=rule)
    assert r.status_code == 201, r.text
    doc = send(client, jaya, 5000)
    assert doc["status"] == "ESCALATED" and any("Partner rule for Nimbus Systems" in x for x in doc["decision_reasons"])
    assert client.patch(f"/api/settings/rules/partners/{r.json()['id']}", headers=admin,
                        json={"enabled": False}).status_code == 200
    assert send(client, jaya, 5000)["status"] == "APPROVED"           # off: no effect on the next document


def test_document_type_can_always_need_a_person(client, admin, jaya, defaults):
    rules = client.get("/api/settings/rules", headers=admin).json()
    inv = next(r for r in rules["doctypes"] if r["doc_type"] == "invoice")
    assert client.patch(f"/api/settings/rules/doctypes/{inv['id']}", headers=admin,
                        json={"mode": "always_review"}).status_code == 200
    assert send(client, jaya, 5000)["status"] == "ESCALATED"


# ── 8-10: workflow switches, history, reset ─────────────────────────────────
def test_confidence_alone_never_approves_when_automatic_approval_is_off(client, admin, jaya, defaults):
    set_policy(client, admin, auto_approve_enabled=False)
    doc = send(client, jaya, 5000)
    assert doc["status"] == "ESCALATED" and doc["confidence"] >= 0.75
    assert "Automatic approval is switched off" in doc["decision_reasons"]


def test_mandatory_review_sends_everything_to_a_person(client, admin, jaya, defaults):
    set_policy(client, admin, mandatory_review=True)
    assert send(client, jaya, 5000)["status"] == "ESCALATED"


def test_settings_history_records_who_and_old_and_new_values(client, admin, defaults):
    before = client.get("/api/settings/policy", headers=admin).json()["values"]["review_sla_minutes"]
    set_policy(client, admin, review_sla_minutes=before + 15)
    top = client.get("/api/settings/history", headers=admin).json()[0]
    assert top["admin"] == "Dr. M. Priya" and top["timestamp"]
    assert {"field": "review_sla_minutes", "old": str(before), "new": str(before + 15)} in top["changes"]


def test_reset_to_defaults(client, admin):
    set_policy(client, admin, leave_max_auto_days=3)
    r = client.post("/api/settings/policy/reset", headers=admin).json()
    assert "leave_max_auto_days" in r["changed"] and r["values"]["leave_max_auto_days"] != 3
    client.post("/api/settings/rules/tiers", headers=admin,
                json={"name": "Extra", "min_amount": 1, "max_amount": 2, "auto_approve": True})
    after = client.post("/api/settings/rules/reset", headers=admin).json()
    assert [t["name"] for t in after["tiers"]] == ["Below Rs 10,000", "Rs 10,000 to Rs 50,000", "Above Rs 50,000"]


def test_settings_are_admin_only(client, jaya, manager):
    for who in (jaya, manager):
        assert client.get("/api/settings/rules", headers=who).status_code == 403
        assert client.post("/api/settings/policy/reset", headers=who).status_code == 403


def test_upload_settings_are_enforced(client, admin, jaya, defaults):
    set_policy(client, admin, allowed_formats=[".pdf"])
    r = upload(client, jaya, "invoice.docx", invoice(5000))
    assert r.status_code == 422
    assert client.get("/api/workflow/meta", headers=jaya).json()["allowed_extensions"] == [".pdf"]


# ── 11-12: safe retry, processing measurements ──────────────────────────────
def test_retry_reuses_the_document_and_adds_an_attempt(client, admin, jaya):
    from app.database.connection import session_scope
    from app.database.models import Document, DocStatus
    doc = send(client, jaya, 5000)
    assert client.post(f"/api/documents/{doc['id']}/retry", headers=jaya).json()["code"] == "not_retryable"
    from datetime import timedelta
    from app.database.base import utcnow
    with session_scope() as db:                                        # as if the server stopped 20 minutes ago
        d = db.get(Document, doc["id"])
        d.status, d.updated_at = DocStatus.PENDING, utcnow() - timedelta(minutes=20)
    total = client.get("/api/documents", headers=jaya).json()["total"]
    r = client.post(f"/api/documents/{doc['id']}/retry", headers=jaya)
    assert r.status_code == 202, r.text
    after = client.get(f"/api/documents/{doc['id']}", headers=jaya).json()
    assert after["status"] == "APPROVED" and after["attempts"] == 2
    assert client.get("/api/documents", headers=jaya).json()["total"] == total          # no copy created
    assert len(client.get(f"/api/workflow/{doc['id']}", headers=jaya).json()["runs"]) == 2


def test_someone_else_cannot_retry(client, jaya, subhiksha):
    doc = send(client, jaya, 5000)
    assert client.post(f"/api/documents/{doc['id']}/retry", headers=subhiksha).status_code in (403, 404)


def test_processing_is_measured_per_stage(client, admin, jaya):
    send(client, jaya, 5000)
    s = client.get("/api/reports/summary", headers=admin).json()
    assert s["measured_runs"] > 0 and s["p95_processing_seconds"] >= 0
    stages = {a["agent"]: a for a in s["agents"]}
    assert stages["Extraction Agent"]["runs"] > 0 and "p95_ms" in stages["Extraction Agent"]


# ── 13-14: administrator accounts ───────────────────────────────────────────
def test_console_password_reset(client, admin):
    from app.core.errors import NotFound
    from app.database.connection import session_scope
    from app.services.auth_service import console_reset_password
    client.post("/api/users", headers=admin, json={"name": "Reset Me", "email": "reset.me@lexora-demo.in",
                                                    "password": "Before@12345", "role": "admin"})
    old = login(client, "reset.me@lexora-demo.in", "Before@12345", "admin")
    with session_scope() as db:
        u = console_reset_password(db, "reset.me@lexora-demo.in", "After@12345")
        assert u.password_hash.startswith("$") and "After" not in u.password_hash     # stored hashed only
    assert client.get("/api/auth/me", headers=old).status_code == 401                   # old sessions end
    assert client.post("/api/auth/login", json={"email": "reset.me@lexora-demo.in", "password": "Before@12345",
                                                "portal": "admin"}).status_code == 401
    login(client, "reset.me@lexora-demo.in", "After@12345", "admin")
    with session_scope() as db, pytest.raises(NotFound):
        console_reset_password(db, "nobody@lexora-demo.in", "After@12345")


def test_existing_account_is_never_overwritten(client, admin):
    from app.core.errors import Conflict
    from app.database.connection import session_scope
    from app.services.auth_service import create_user
    with session_scope() as db, pytest.raises(Conflict):
        create_user(db, name="Imposter", email="admin@lexora-demo.in", password="Other@12345", role="admin")
    login(client, "admin@lexora-demo.in", "Admin@12345", "admin")                       # still the same password
    me = client.get("/api/auth/me", headers=admin).json()
    assert me["email"] == "admin@lexora-demo.in"
    assert "password_hash" not in me and "Admin@12345" not in str(me)              # never sent to the browser


# ── 15-16: assistant ────────────────────────────────────────────────────────
def ask(client, who, text):
    r = client.post("/api/chatbot/message", headers=who, json={"message": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_greeting_thanks_and_fallback(client, jaya):
    assert ask(client, jaya, "Hi")["reply"] == "Hello! How can I help you today?"
    assert ask(client, jaya, "thank you")["reply"].startswith("You're welcome")
    r = ask(client, jaya, "what is the capital of mars")
    assert "didn't understand" in r["reply"] and r["suggestions"]


def test_counts_follow_ups_and_typos(client, admin, jaya, subhiksha, defaults):
    set_policy(client, admin, mandatory_review=True)
    doc = send(client, jaya, 5000)
    mine = ask(client, jaya, "how many documents are awaiting approval?")["reply"]
    assert "awaiting" in mine
    assert doc["reference"] in ask(client, jaya, f"status of {doc['reference']}")["reply"]
    why = ask(client, jaya, "why was this document escalated?")["reply"]
    assert doc["reference"] in why and "Mandatory human review" in why
    assert ask(client, jaya, "show pendng documnets")["cards"]                      # misspelt, still understood
    theirs = ask(client, subhiksha, f"status of {doc['reference']}")["reply"]
    assert "can't find" in theirs                                                   # never another user's document
    assert ask(client, jaya, "recently uploaded")["cards"][0]["id"] == doc["id"]


def test_a_bare_why_explains_the_document_just_shown(client, admin, jaya, defaults):
    set_policy(client, admin, mandatory_review=True)
    doc = send(client, jaya, 5000)
    ask(client, jaya, f"status of {doc['reference']}")
    why = ask(client, jaya, "why?")
    assert doc["reference"] in why["reply"] and "Reasons:" in why["reply"]
    listed = ask(client, jaya, "show pending documents")
    assert doc["reference"] in listed["reply"]                                     # a list names its documents
    after = ask(client, jaya, "why")["reply"]
    assert "Reasons:" in after or after.startswith("Which one?")                    # one explained, or a choice
    assert "didn't understand" not in ask(client, jaya, "reason")["reply"]


def test_the_same_message_twice_is_answered_once(client, jaya):
    n = len(client.get("/api/chatbot/history?limit=100", headers=jaya).json())
    a = ask(client, jaya, "summary please")
    b = ask(client, jaya, "summary please")
    assert b.get("duplicate") and a["reply"] == b["reply"]
    assert len(client.get("/api/chatbot/history?limit=100", headers=jaya).json()) == n + 1


def test_greeting_variants(client, jaya):
    assert ask(client, jaya, "Hii")["reply"] == "Hello! How can I help you today?"
    assert ask(client, jaya, "hiii")["reply"] == "Hey! What would you like to know?"
    assert ask(client, jaya, "Good morning")["reply"] == "Good morning! How can I assist you?"


def test_documents_left_unfinished_by_a_restart_are_processed_again(client, admin, jaya):
    from app.database.connection import session_scope
    from app.database.models import Document, DocStatus
    from app.workflow.orchestrator import process_document, resume_interrupted
    doc = send(client, jaya, 5000)
    decided = send(client, jaya, 6000)
    with session_scope() as db:                                        # as if the server stopped mid-run
        db.get(Document, doc["id"]).status = DocStatus.UNDER_REVIEW
        db.get(Document, doc["id"]).latest_run.finished_at = None
    with session_scope() as db:
        ids = resume_interrupted(db)
    assert doc["id"] in ids and decided["id"] not in ids
    for i in ids:
        process_document(i)
    after = client.get(f"/api/documents/{doc['id']}", headers=jaya).json()
    assert after["status"] == "APPROVED" and after["attempts"] == 2
    queues = client.get("/api/reports/summary", headers=admin).json()["queues"]
    assert set(queues) == {"manager", "admin", "senior_admin"}


def test_first_account_defaults_to_senior_administrator():
    """On a fresh deployment the first account must be able to grant the senior role (the test setup overrides this)."""
    from app.config import Settings
    assert Settings.model_fields["bootstrap_admin_role"].default == "senior_admin"


def test_upload_while_the_model_is_unavailable_goes_to_a_person(client, admin, jaya, monkeypatch, tmp_path):
    import app.agents.classification_agent as ca
    from app.agents.decision_agent import MODEL_UNAVAILABLE_REASON
    from app.ml.predict import DocumentClassifier
    broken = tmp_path / "model"
    broken.mkdir()
    (broken / "vectorizer.pkl").write_bytes(b"corrupted")
    (broken / "classifier.pkl").write_bytes(b"corrupted")
    monkeypatch.setattr(ca, "get_classifier", lambda: DocumentClassifier(model_dir=broken))
    doc = send(client, jaya, 5000)                                  # approved automatically when the model works
    assert doc["status"] == "ESCALATED" and doc["decision_reasons"][0] == MODEL_UNAVAILABLE_REASON
    seen = str(client.get(f"/api/workflow/{doc['id']}", headers=jaya).json())
    assert "corrupted" not in seen and "Traceback" not in seen and "pickle" not in seen.lower()


# ── finalisation: time questions, Excel / PDF export, e-mailed notices ──────────────────────────────────

def test_assistant_answers_time_questions(client, jaya):
    doc = send(client, jaya, 5000)
    today = ask(client, jaya, "what did I upload today?")["reply"]
    assert "uploaded today" in today and (doc["reference"] or "") in today
    assert "last week" in ask(client, jaya, "my last week documents")["reply"]
    assert ask(client, jaya, "how many invoices did I upload this month?")["reply"].split()[0].isdigit()


def test_export_as_excel_and_pdf(client, jaya):
    import io
    import zipfile
    send(client, jaya, 4000)
    x = client.get("/api/reports/export", params={"format": "xlsx"}, headers=jaya)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    names = zipfile.ZipFile(io.BytesIO(x.content)).namelist()
    assert "xl/worksheets/sheet1.xml" in names and "xl/workbook.xml" in names
    p = client.get("/api/reports/export", params={"format": "pdf"}, headers=jaya)
    assert p.status_code == 200 and p.content.startswith(b"%PDF") and p.content.rstrip().endswith(b"%%EOF")
    assert client.get("/api/reports/export", params={"format": "exe"}, headers=jaya).status_code == 422
    assert client.get("/api/reports/export", headers=jaya).headers["content-type"].startswith("text/csv")


def test_notices_are_emailed_when_smtp_is_set(client, jaya, monkeypatch):
    import time
    from app.config import settings
    from app.services import email_service
    sent = []
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(email_service, "send_email", lambda to, subject, text: sent.append((to, subject, text)) or True)
    send(client, jaya, 3000)
    for _ in range(40):
        if sent:
            break
        time.sleep(0.05)
    assert sent and sent[0][1].startswith("Lexora: ") and "Open Lexora:" in sent[0][2]
    monkeypatch.setattr(settings, "email_notifications", False)
    sent.clear()
    send(client, jaya, 3100)
    time.sleep(0.3)
    assert not sent


def test_assistant_answers_in_tamil(client, jaya):
    send(client, jaya, 5000)
    r = client.post("/api/chatbot/message", json={"message": "சுருக்கம்", "lang": "ta"}, headers=jaya).json()
    assert "ஆவண" in r["reply"]
    assert client.post("/api/chatbot/message", json={"message": "summary", "lang": "xx"}, headers=jaya).status_code == 422


def test_microphone_is_allowed_for_lexora_only(client):
    policy = client.get("/api/health").headers.get("Permissions-Policy", "")
    assert "microphone=(self)" in policy and "camera=()" in policy
