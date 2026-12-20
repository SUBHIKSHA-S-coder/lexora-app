"""
End-to-end API tests: uploads, the six-agent workflow, reviews, permissions, reports, chatbot.
"""
import pytest

from tests.conftest import (INVOICE_TEXT, LEAVE_TEXT, UNRELATED_TEXT, make_docx, make_pdf, make_scanned_pdf,
                            tesseract_available, upload)

FINAL = {"APPROVED", "REJECTED", "ESCALATED"}


def test_health_checks_database(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["database"] == "ok"
    assert r.headers["X-Request-ID"] and r.headers["X-Content-Type-Options"] == "nosniff"


def test_requests_without_token_are_refused(client):
    r = client.get("/api/documents")
    assert r.status_code == 401 and r.json()["code"] == "not_authenticated"


def test_employee_cannot_use_admin_endpoints(client, jaya):
    assert client.get("/api/users", headers=jaya).status_code == 403
    assert client.get("/api/workflow/queue", headers=jaya).status_code == 403
    assert client.put("/api/settings/policy", headers=jaya, json={"leave_max_auto_days": 30}).status_code == 403


def test_upload_valid_pdf(client, jaya):
    r = upload(client, jaya, "invoice.pdf", make_pdf(INVOICE_TEXT), "application/pdf")
    assert r.status_code == 202, r.text
    doc = r.json()["documents"][0]
    assert doc["status"] in FINAL and doc["document_type"] == "invoice" and 0 <= doc["confidence"] <= 1


def test_upload_valid_docx(client, jaya):
    doc = upload(client, jaya, "leave.docx", make_docx(LEAVE_TEXT)).json()["documents"][0]
    d = client.get(f"/api/documents/{doc['id']}", headers=jaya).json()
    assert "Casual Leave" in d["text_preview"] and d["extraction_method"] == "python-docx"
    assert d["document_type"] == "leave" and d["scores"]["leave"] > 0.5 and len(d["sha256"]) == 64


def test_upload_unsupported_and_renamed_files(client, jaya):
    r = upload(client, jaya, "notes.exe", b"MZ\x90\x00binary")
    assert r.status_code == 422 and "not supported" in r.json()["detail"]
    assert upload(client, jaya, "invoice.pdf", b"just text pretending to be a pdf").status_code == 422


@pytest.mark.skipif(not tesseract_available(), reason="Tesseract OCR engine not installed")
def test_upload_scanned_pdf_uses_ocr(client, jaya):
    r = upload(client, jaya, "scan.pdf", make_scanned_pdf(INVOICE_TEXT), "application/pdf")
    d = client.get(f"/api/documents/{r.json()['documents'][0]['id']}", headers=jaya).json()
    assert "OCR" in d["extraction_method"] and "invoice" in d["text_preview"].lower()


def test_every_agent_is_logged_and_findings_stored(client, jaya):
    doc = upload(client, jaya, "invoice2.pdf", make_pdf(INVOICE_TEXT)).json()["documents"][0]
    wf = client.get(f"/api/workflow/{doc['id']}", headers=jaya).json()
    assert [l["agent_name"] for l in wf["runs"][-1]["logs"]] == [
        "Ingestion Agent", "Extraction Agent", "Classification Agent", "Decision Agent", "Escalation Agent",
        "Notification Agent"]
    d = client.get(f"/api/documents/{doc['id']}", headers=jaya).json()
    assert d["decision_reasons"] and isinstance(d["risk_flags"], list)


def test_duplicate_upload_goes_to_review(client, subhiksha):
    data = make_pdf(INVOICE_TEXT.replace("INV-2025-10001", "INV-2025-10099"))
    assert upload(client, subhiksha, "a.pdf", data).json()["documents"][0]["status"] == "APPROVED"
    assert upload(client, subhiksha, "a-again.pdf", data).json()["documents"][0]["status"] == "ESCALATED"


def test_low_confidence_escalated_and_reviewed(client, admin, jaya):
    doc = upload(client, jaya, "story.docx", make_docx(UNRELATED_TEXT)).json()["documents"][0]
    assert doc["status"] == "ESCALATED" and doc["assigned_reviewer_id"] is not None
    assert client.post(f"/api/workflow/{doc['id']}/approve", headers=jaya, json={}).status_code == 403
    stale = client.post(f"/api/workflow/{doc['id']}/approve", headers=admin, json={"version_id": doc["version_id"] - 1})
    assert stale.status_code == 409 and stale.json()["code"] == "stale_record"
    r = client.post(f"/api/workflow/{doc['id']}/approve", headers=admin,
                    json={"comments": "Checked manually", "version_id": doc["version_id"]})
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    wf = client.get(f"/api/workflow/{doc['id']}", headers=jaya).json()
    assert wf["approvals"][0]["comments"] == "Checked manually" and wf["approvals"][0]["reviewer_name"]
    assert client.post(f"/api/workflow/{doc['id']}/reject", headers=admin, json={}).status_code == 409
    notes = client.get("/api/notifications", headers=jaya).json()
    assert any("approved by" in n["message"] for n in notes["items"])


def test_documents_are_paginated_sorted_filtered(client, jaya):
    r = client.get("/api/documents?page=1&page_size=2&sort=-created_at", headers=jaya).json()
    assert len(r["items"]) <= 2 and r["total"] >= 3 and r["pages"] >= 2
    only = client.get("/api/documents?type=leave", headers=jaya).json()["items"]
    assert only and all(d["document_type"] == "leave" for d in only)
    assert client.get("/api/documents?status=NOPE", headers=jaya).status_code == 422
    bad_sort = client.get("/api/documents?sort=password_hash", headers=jaya)       # unknown keys fall back to id
    assert bad_sort.status_code == 200


def test_employee_isolation(client, jaya, subhiksha, admin):
    other = upload(client, subhiksha, "private.docx", make_docx(LEAVE_TEXT)).json()["documents"][0]
    me = client.get("/api/auth/me", headers=jaya).json()
    assert all(d["user_id"] == me["id"] for d in client.get("/api/documents?page_size=200", headers=jaya).json()["items"])
    for url in (f"/api/documents/{other['id']}", f"/api/documents/{other['id']}/file", f"/api/workflow/{other['id']}"):
        assert client.get(url, headers=jaya).status_code == 403
    assert client.delete(f"/api/documents/{other['id']}", headers=jaya).status_code == 403
    assert client.get("/api/documents", headers=admin).json()["total"] > client.get("/api/documents", headers=jaya).json()["total"]


def test_reports_are_scoped_and_exported(client, jaya, admin):
    mine, allr = client.get("/api/reports/summary", headers=jaya).json(), client.get("/api/reports/summary", headers=admin).json()
    assert allr["total"] > mine["total"] > 0 and "model" in allr and "model" not in mine
    assert sum(r["total"] for r in mine["by_type"]) == mine["total"]
    assert sum(r["total"] for r in allr["by_department"]) == allr["total"] and "by_department" not in mine
    assert allr["chatbot"]["answered"] >= allr["chatbot"]["last_24h"] >= 0
    csv_text = client.get("/api/reports/export?type=leave", headers=jaya).text
    assert csv_text.startswith("id,reference") and "leave" in csv_text


def test_chatbot_only_reports_permitted_data(client, jaya, subhiksha):
    other = upload(client, subhiksha, "secret.docx", make_docx(LEAVE_TEXT)).json()["documents"][0]
    r = client.post("/api/chatbot/message", headers=jaya, json={"message": f"status of document {other['id']}"})
    assert "can't find" in r.json()["reply"]
    assert client.get("/api/chatbot/history", headers=jaya).json()[-1]["message"].startswith("status of")
