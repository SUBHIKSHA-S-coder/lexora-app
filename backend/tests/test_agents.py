"""
Unit tests for agents that need no database or web server.
"""
import pytest

from app.services.policy import DEFAULTS, Policy
from tests.conftest import INVOICE_TEXT, LEAVE_TEXT


def decide(*a, **k):
    from app.agents.decision_agent import decide as _decide
    k.setdefault("policy", DEFAULTS)
    return _decide(*a, **k)


def test_validator_rejects_unsupported_and_fake_files():
    from app.utils.file_validator import FileValidationError, validate_upload
    with pytest.raises(FileValidationError, match="not supported"):
        validate_upload("virus.exe", b"MZ\x90\x00")
    with pytest.raises(FileValidationError, match="does not look like"):
        validate_upload("fake.pdf", b"this is not a pdf")
    with pytest.raises(FileValidationError, match="empty"):
        validate_upload("empty.pdf", b"")
    assert validate_upload("ok.PDF", b"%PDF-1.7 ...") == ".pdf"


def test_routine_invoice_is_approved():
    r = decide("invoice", INVOICE_TEXT, 0.97)
    assert r["decision"] == "APPROVE", r["reasons"]
    assert r["reference"] == "INV-2025-10001"
    assert r["fields"]["grand_total"] == 11800.0


def test_invoice_total_mismatch_is_rejected():
    bad = INVOICE_TEXT.replace("Grand Total  Rs. 11,800.00", "Grand Total  Rs. 14,800.00")
    r = decide("invoice", bad, 0.97)
    assert r["decision"] == "REJECT"
    assert any("does not match" in x for x in r["reasons"])


def test_invoice_without_po_is_escalated():
    r = decide("invoice", INVOICE_TEXT.replace("PO Number: PO-41234", "PO Number: -"), 0.97)
    assert r["decision"] == "ESCALATE"


@pytest.mark.parametrize("conf,expected", [(0.30, "ESCALATE"), (0.60, "ESCALATE"), (0.95, "APPROVE")])
def test_confidence_bands(conf, expected):
    """< 0.45 and 0.45-0.74 always go to a person; >= 0.75 is decided by the rules."""
    assert decide("invoice", INVOICE_TEXT, conf)["decision"] == expected


def test_leave_rules():
    assert decide("leave", LEAVE_TEXT, 0.95)["decision"] == "APPROVE"
    over = LEAVE_TEXT.replace("Number of Days: 2", "Number of Days: 9").replace("To Date: 13/02/2025", "To Date: 20/02/2025")
    r = decide("leave", over, 0.95)
    assert r["decision"] == "REJECT" and "only 6 days" in r["reasons"][0]


def test_unreadable_required_field_never_approves():
    r = decide("invoice", INVOICE_TEXT.replace("Grand Total  Rs. 11,800.00", "Grand Total  ~~~"), 0.97)
    assert r["decision"] != "APPROVE"


def test_duplicate_upload_is_escalated():
    assert decide("invoice", INVOICE_TEXT, 0.97, duplicate_of=7)["decision"] == "ESCALATE"


def test_classifier_returns_probability():
    from app.ml.predict import DocumentClassifier
    p = DocumentClassifier().predict(INVOICE_TEXT)
    assert p["category"] == "invoice"
    assert 0.0 <= p["confidence"] <= 1.0
    assert abs(sum(p["scores"].values()) - 1.0) < 0.01


def test_policy_changes_decisions():
    """Thresholds come from the (database) policy, not from code."""
    strict = Policy(**{**DEFAULTS.model_dump(), "invoice_auto_approve_limit": 5000})
    assert decide("invoice", INVOICE_TEXT, 0.97, policy=strict)["decision"] == "ESCALATE"


def test_policy_validation():
    with pytest.raises(ValueError):
        Policy(**{**DEFAULTS.model_dump(), "low_confidence": 0.8, "high_confidence": 0.7})
