"""
Robustness on paperwork that does not look like the training templates (no database needed):
  - other label wording, column layouts, date formats, prose leave requests
  - sign-off lines that exist but are blank or "pending" are rejected, not just escalated
  - a supplier GSTIN on the letterhead counts; the buyer's GSTIN never does
  - documents of none of the five types are not trusted, however sure the model looks
"""
import random

import pytest

from app.agents.decision_agent import decide
from app.ml.augment import augment
from app.ml.predict import get_classifier
from app.services.policy import DEFAULTS
from app.utils.field_extractor import extract_fields, parse_date


def fields(kind, text):
    return extract_fields(kind, text)[0]


def test_date_formats():
    assert str(parse_date("12.02.2025")) == "2025-02-12"
    assert str(parse_date("Dated: 03-Mar-2025")) == "2025-03-03"
    assert str(parse_date("03 March 2025")) == "2025-03-03"
    assert str(parse_date("05/03/2025")) == "2025-03-05"


GT_INVOICE = """GT TRADERS & SUPPLIERS
GSTIN/UIN: 33AAFCG2231K1ZB
TAX INVOICE
Invoice #: GT/2025-26/0147            Dated: 03-Mar-2025
Buyer's Order No.: PO-88213           Payment due: 02-Apr-2025
Buyer: Sri Lakshmi Engineering Works, Buyer GSTIN: 33AABCS1111K1Z2
Taxable Value                                              42,500.00
CGST 9%                                                    3,825.00
SGST 9%                                                    3,825.00
Total Invoice Value                                        50,150.00"""


def test_invoice_with_other_label_wording():
    f = fields("invoice", GT_INVOICE)
    assert f["invoice_no"] == "GT/2025-26/0147"
    assert parse_date(f["invoice_date"]) and parse_date(f["due_date"])
    assert f["po_number"] == "PO-88213" and f["vendor_gstin"] == "33AAFCG2231K1ZB"   # not the buyer's
    assert (f["subtotal"], f["tax"], f["grand_total"]) == (42500.0, 7650.0, 50150.0)


def test_buyer_gstin_is_never_taken_as_the_supplier_gstin():
    pdf_text = "TAX INVOICE\nInvoice No:\nINV-2025-1\nBill To:\nTechCorp\nBuyer GSTIN:\n29AACCT4821K1Z5\nGrand Total Rs. 100.00"
    assert fields("invoice", pdf_text)["vendor_gstin"] == ""
    assert any("GSTIN" in r for r in decide("invoice", pdf_text, 0.99, policy=DEFAULTS)["reasons"])


def test_report_reviewer_in_a_second_column_and_blank_signoff():
    ok = "PROJECT STATUS REPORT\nReport No: RPT-1\nPrepared by: Harish Kumar    Reviewed by: Meera Nair\n"
    assert fields("report", ok)["reviewed_by"] == "Meera Nair"
    for blank in ("Reviewer sign-off: ____________", "Reviewer sign-off: pending", "Approved by: -",
                  "Reviewed By Date of Submission: 310372024. =Ss*=CS",          # OCR ran into the next field
                  "Reviewed By: Date of 16/08/2025"):
        f = fields("report", "FINANCIAL SUMMARY REPORT\nReport No: RPT-2\nPrepared by: Nithya\n" + blank)
        assert f["reviewed_by"] == "", blank
    no_line = fields("report", "INVENTORY REPORT\nReport No: RPT-3\nPrepared by: P. Senthil")
    assert no_line["reviewed_by"] is None                       # unknown, not "missing": a person checks


def test_report_counts_given_as_numbers():
    f = fields("report", "INTERNAL AUDIT REPORT\nAudit findings: 5\nVariance: -18.0%\nItems below reorder level: 4")
    assert f["audit_issues"] == 5 and f["items_to_reorder"] == 4 and f["variance_pct"] == -18.0


def test_leave_letter_in_prose():
    letter = """Date: 05/03/2025
Subject: Request for casual leave
I request you to kindly grant me Casual Leave for 2 days from 10/03/2025 to 11/03/2025.
My casual leave balance is 6 days.
Employee Name: Lakshmi Narayanan   Employee ID: EMP2211"""
    f = fields("leave", letter)
    assert (f["leave_type"], f["num_days"], f["leave_balance"]) == ("Casual Leave", 2, 6)
    assert parse_date(f["from_date"]) and parse_date(f["to_date"]) and parse_date(f["applied_on"])
    assert decide("leave", letter, 0.95, policy=DEFAULTS)["decision"] == "APPROVE"


def test_leave_balance_label_variants():
    for line, bal in (("Leave Balance: Casual Leave 5", 5), ("Available Balance: 8 days", 8),
                      ("I have 3 casual leaves remaining", 3)):
        assert fields("leave", "LEAVE APPLICATION\nLeave Type: Casual Leave\nNumber of Days: 1\n" + line)["leave_balance"] == bal
    # an e-mail sender is not a leave date
    f = fields("leave", "From: Priya S <priya@x.in>\nSubject: leave\nKindly grant 1 day sick leave for 11/03/2025")
    assert f["from_date"] == "" and f["num_days"] == 1


def test_contract_signatures_on_one_line_and_notice_in_months():
    t = """LEASE AGREEMENT
Start Date: 01/05/2025       End Date: 30/04/2027
Term: 24 months
Termination: 3 months notice
Signed for the Lessor: K. Balaji       Signed for the Lessee: R. Venkatesh"""
    f = fields("contract", t)
    assert f["signed_by_both"] is True and f["notice_days"] == 90
    blank = t.replace("R. Venkatesh", "____________")
    assert fields("contract", blank)["signed_by_both"] is False


def test_out_of_scope_document_is_not_trusted():
    recipe = ("Chettinad chicken curry. Ingredients: 500 g chicken, 2 onions, 3 tomatoes, 1 tbsp pepper, curry "
              "leaves. Method: roast the spices, add onions and cook for 10 minutes. Serves 4.")
    p = get_classifier().predict(recipe)
    if get_classifier().classifier is None:      # keyword fallback has no vocabulary check
        return
    assert p["out_of_scope"] is True and p["confidence"] < DEFAULTS.low_confidence
    assert decide(p["category"], recipe, p["confidence"], policy=DEFAULTS)["decision"] == "ESCALATE"


def test_template_documents_stay_in_scope():
    inv = GT_INVOICE + "\nHSN 7216\nAmount in words: Fifty Thousand only\nAuthorised Signatory"
    p = get_classifier().predict(inv)
    assert p["category"] == "invoice" and not p["out_of_scope"]


def test_augmentation_keeps_text_and_is_repeatable():
    t = "TAX INVOICE\nInvoice No: INV-1\nGrand Total: Rs. 100\nSeller: A\nPO Number: PO-1234\nDue Date: 01/01/2025\nX\nY"
    a, b = augment(t, random.Random(3)), augment(t, random.Random(3))
    assert a == b and a.strip()


def test_empty_po_field_stays_empty():
    """OCR of a blank 'PO Number:' gives '.' or runs into the next label; neither is a PO number."""
    for blank in ("PO Number: .\nPayment Terms: Net 30 days", "PO Number: :\nPayment Terms: Net 60 days", "PO Number:\n"):
        t = "TAX INVOICE\nInvoice No: INV-2025-10359\n" + blank + "\nSeller GSTIN: 33AAFCG2231K1ZB"
        assert fields("invoice", t)["po_number"] == "", blank
    assert fields("invoice", "Buyer's Order No.: 4500012345")["po_number"] == "4500012345"


# ── found by the field-level evaluation (app/ml/evaluate_fields.py) ────────────────────────────
@pytest.mark.parametrize("ocr, gstin", [
    ("O7LMUFQI763Q1ZW", "07LMUFQ1763Q1ZW"),        # O -> 0 and I -> 1 where digits must be
    ("32MMUYT2948212X", "32MMUYT2948Z1ZX"),        # 2 -> Z where letters must be
    ("32UEUSI7393HIZR", "32UEUSI7393H1ZR"),        # entity number read as I
    ("33AVLTA8297I1ZO", "33AVLTA8297I1ZO"),        # already right: unchanged
])
def test_gstin_ocr_repair(ocr, gstin):
    from app.utils.field_extractor import repair_gstin
    assert repair_gstin(ocr) == gstin


def test_blank_seller_gstin_never_takes_the_buyers():
    t = "Seller: Saffron Media House\nSeller GSTIN: -\nBuyer GSTIN: 29AACCT4821K1Z5\nGrand Total Rs. 100.00"
    assert fields("invoice", t)["vendor_gstin"] == ""
    assert fields("invoice", "Seller GSTIN: 24JFJZF8953F 1ZH\nBuyer GSTIN: 29AACCT4821K1Z5")["vendor_gstin"] == "24JFJZF8953F1ZH"
    assert fields("invoice", "Seller GSTIN:\n33AVLTA8297I1ZO\nBill To: X")["vendor_gstin"] == "33AVLTA8297I1ZO"   # PDF text


def test_negative_total_stays_negative():
    assert fields("invoice", "Sub Total Rs. 3,600.00\nGrand Total\n-Rs. 2,675.00")["grand_total"] == -2675.0


def test_liability_wrapped_over_two_lines():
    t = ("5. Liability. Total liability of either party is limited to the total fees paid in the\n"
         "preceding 12 months.\n6. Governing Law. Courts of Kochi.")
    assert fields("contract", t)["liability"] == "limited to the total fees paid in the preceding 12 months"


@pytest.mark.parametrize("row, balance", [
    ("Casual Leave 8 5 3", 3),
    ("Casual Leave 7 8 : 5 . 3", 3),               # OCR noise in front: 8 - 5 = 3 identifies the balance
    ("Casual Leave 12 i 11", 11),                  # a lone 1 read as i
    ("Casual Leave\n12\n3\n9", 9),                 # PDF text: one cell per line
    ("Sick Leave 7 re 5 . .", None),               # a cell lost: not guessed
    ("Casual Leave 12 3 7", None),                 # does not add up: not guessed (could be read too high)
    ("Casual Leave 12 3 | 9", 9),                  # "|" is a table border, not a 1
])
def test_leave_balance_must_add_up(row, balance):
    t = f"LEAVE BALANCE\nLeave Type Entitled Availed Balance\n{row}\nDECLARATION"
    assert fields("leave", t)["leave_balance"] == balance


def test_field_evaluation_matching_rules():
    from app.ml.evaluate_fields import matches
    assert matches("po_number", "", "") and not matches("po_number", "PO-12345", "")   # invented value = error
    assert matches("invoice_date", "17.05.2024", "17/05/2024")
    assert matches("grand_total", 5546.0, "5546.0") and not matches("grand_total", 5546.5, "5546.0")
    assert matches("reviewed_by", "", "____________")                                  # blank sign-off line
    assert matches("from", "Aishwarya Iyer <aishwarya.iyer@techcorp.in>", "Aishwarya Iyer")
    assert matches("jurisdiction", "Courts of Ahmedabad", "Ahmedabad")
    assert matches("signed_by_both", True, "True") and matches("medical_certificate", "No", "No")


@pytest.mark.parametrize("days, balance", [(3, 5), (9, 7), (6, None)])
def test_lost_balance_cell_is_used_only_when_the_decision_is_the_same_either_way(days, balance):
    """'12 5': entitled 12 + availed 5 (balance 7), or a lost cell + balance 5. 3 days fit either way, 9 days fit
    neither way, 6 days depend on the reading - then the balance stays unread and a person decides."""
    t = (f"LEAVE BALANCE\nLeave Type Entitled Availed Balance\nCasual Leave 12 5\nDECLARATION\n"
         f"Leave Type: Casual Leave\nNumber of Days: {days}")
    assert fields("leave", t)["leave_balance"] == balance


def test_ocr_wreckage_is_not_a_signature_or_an_amount():
    t = """SOFTWARE LICENSE AGREEMENT
Effective Date: 09/07/2025
End Date: 08/07/2026
2. Term. This agreement is valid for 12 months from the effective date.
3. Payment. Consideration of Rs. 4,91 600.00 per month, payable within 30 days of invoice.
For TechCorp India Pvt Ltd Signed: Arjun Date: 09/07/2025
For Orion Datatech Pvt Ltd Signed: ste:"""
    f = fields("contract", t)
    assert f["signed_by_both"] is False                 # "ste:" is what OCR made of a blank line
    assert f["value"] is None                           # not Rs 491: left unread, so the contract is escalated
    ok = t.replace("Rs. 4,91 600.00", "Rs. 4,91,600.00").replace("Signed: ste:", "Signed: Meena")
    f = fields("contract", ok)
    assert f["signed_by_both"] is True and f["value"] == 491600.0 and f["annualised_value"] == 491600.0 * 12


# ── amounts damaged by OCR (found in dataset/processed/field_errors_scans.csv) ──────────────────
@pytest.mark.parametrize("printed, value", [
    ("1,27.910.00", 127910.0), ("2.22.400.00", 222400.0), ("82:840.00", 82840.0), ("2.50,000.00", 250000.0),
    ("9,00,000.00", 900000.0), ("12,345,678.90", 12345678.9), ("1500", 1500.0), ("60,094.80", 60094.8),
    ("4,05,330000", None), ("2,29,6", None), ("1,2,3,4", None), ("60,09", None), ("23,023,80", 23023.8),
])
def test_amount_separators_repaired_or_refused(printed, value):
    from app.utils.field_extractor import parse_amount
    assert parse_amount(printed) == value


INV = """TAX INVOICE
Invoice No: INV-2024-10350
Invoice Date: 05/03/2024
Due Date: 04/04/2024
PO Number: PO-41234
Seller GSTIN: 33AVLTA8297I1ZO
Sub Total Rs. {sub}
IGST @ 18% Rs{sep} {tax}
Grand Total Rs. {tot}"""


def test_separator_slips_on_an_invoice_no_longer_reject_it():
    t = INV.format(sub="2.22.400.00", sep=".", tax="40,032.00", tot="2.62.432.00")      # invoice_scan_0050
    assert decide("invoice", t, 0.99, policy=DEFAULTS)["decision"] == "APPROVE"
    t = INV.format(sub="3,33,860.00", sep=",", tax="60,094.80", tot="3,93,954.80")      # "Rs," - invoice_scan_0045
    assert fields("invoice", t)["tax"] == 60094.8


def test_unreadable_amounts_go_to_a_person_never_auto_approve():
    # all three wrecked the same way: the old reading (2.22 + 0.40 = 2.62) added up and looked like a Rs 2.62 bill
    t = INV.format(sub="2,22,4", sep=".", tax="40,0", tot="2,62,4")
    r = decide("invoice", t, 0.99, policy=DEFAULTS)
    assert r["decision"] == "ESCALATE" and any("grand total" in x for x in r["reasons"])
    # one unreadable GST line: GST unknown, not "totals do not match" (which would reject a valid bill)
    t = INV.format(sub="3,33,860.00", sep=".", tax="60,09", tot="3,93,954.80")
    f = fields("invoice", t)
    assert f["tax"] is None and decide("invoice", t, 0.99, policy=DEFAULTS)["decision"] != "REJECT"


def test_unreadable_contract_value_is_escalated():
    t = """SERVICE AGREEMENT
Effective Date: 01/04/2025
End Date: 31/03/2026
2. Term. This agreement is valid for 12 months from the effective date.
3. Payment. Consideration of Rs. 2,29,6 per month, payable within 30 days of invoice.
4. Termination. Either party may terminate with 30 days written notice.
5. Liability. Total liability of either party is limited to the total fees paid in the preceding 12 months.
Signed: Arjun
Signed: Meena"""
    f = fields("contract", t)
    assert f["value"] is None and f["annualised_value"] is None
    r = decide("contract", t, 0.99, policy=DEFAULTS)
    assert r["decision"] == "ESCALATE" and any("contract value" in x for x in r["reasons"])
    assert decide("contract", t.replace("2,29,6", "1,29,600.00"), 0.99, policy=DEFAULTS)["decision"] == "APPROVE"


def test_a_damaged_amount_never_borrows_the_next_lines_amount():
    t = "Sub Total = R8 4,05,330000\nIGST @ 18% . Rs. 72,959.40\nGrand Total Rs. 4,78,289.40"   # invoice_scan_0069
    f = fields("invoice", t)
    assert f["subtotal"] is None and f["tax"] == 72959.4 and f["grand_total"] == 478289.4
    assert fields("invoice", "Grand Total\nRs. 4,78,289.40")["grand_total"] == 478289.4          # PDF layout still works




# ── trained model unavailable: no document may be decided automatically ──────────
def _fallback_classifier(tmp_path, files: dict | None = None):
    from app.ml import predict
    for name, data in (files or {}).items():
        (tmp_path / name).write_bytes(data)
    return predict.DocumentClassifier(model_dir=tmp_path)


def test_missing_model_files_mean_unavailable(tmp_path, caplog):
    from app.ml import predict
    with caplog.at_level("WARNING", logger="app.ml.predict"):
        clf = _fallback_classifier(tmp_path)
    assert not clf.available and clf.mode == "Keyword fallback"
    assert any("No trained model" in r.getMessage() for r in caplog.records)
    from tests.conftest import INVOICE_TEXT
    p = clf.predict(INVOICE_TEXT)
    assert p["fallback"] and p["confidence"] <= predict.FALLBACK_MAX_CONFIDENCE


def test_corrupted_model_files_mean_unavailable(tmp_path, caplog):
    with caplog.at_level("ERROR", logger="app.ml.predict"):
        clf = _fallback_classifier(tmp_path, {"vectorizer.pkl": b"not a pickle", "classifier.pkl": b"\x80\x05garbage"})
    assert not clf.available
    assert any("Could not load the model" in r.getMessage() for r in caplog.records)


def test_incompatible_model_files_mean_unavailable(tmp_path):
    import joblib
    joblib.dump({"a": 1}, tmp_path / "vectorizer.pkl")            # valid pickles, but not a fitted model
    joblib.dump([1, 2, 3], tmp_path / "classifier.pkl")
    from app.ml import predict
    assert not predict.DocumentClassifier(model_dir=tmp_path).available


def _run_agents(monkeypatch, tmp_path, text, policy=None):
    import app.agents.classification_agent as ca
    from app.agents.decision_agent import DecisionAgent
    from app.services.policy import Policy
    clf = _fallback_classifier(tmp_path)
    monkeypatch.setattr(ca, "get_classifier", lambda: clf)
    ctx = {"text": text, "policy": policy or Policy()}
    ca.ClassificationAgent().run(ctx)
    DecisionAgent().run(ctx)
    return ctx


def test_unavailable_model_never_approves_even_with_the_bar_lowered(monkeypatch, tmp_path):
    from app.agents.decision_agent import MODEL_UNAVAILABLE_REASON
    from app.services.policy import Policy
    from tests.conftest import INVOICE_TEXT, LEAVE_TEXT
    for text in (INVOICE_TEXT, LEAVE_TEXT):                       # both approved when the model is loaded
        for bar in (0.75, 0.55, 0.5):
            ctx = _run_agents(monkeypatch, tmp_path, text, Policy(high_confidence=bar, low_confidence=0.45))
            assert ctx["model_unavailable"] and ctx["confidence"] < bar
            assert ctx["decision"]["decision"] == "ESCALATE"
            assert ctx["decision"]["reasons"][0] == MODEL_UNAVAILABLE_REASON


def test_unavailable_model_overrides_rejections_and_routing_too(monkeypatch, tmp_path):
    from app.agents.decision_agent import DecisionAgent, decide
    from tests.conftest import INVOICE_TEXT
    wrong_total = INVOICE_TEXT.replace("Grand Total  Rs. 11,800.00", "Grand Total  Rs. 18,100.00")
    assert decide("invoice", wrong_total, 0.99)["decision"] == "REJECT"          # with the model: rejected
    assert _run_agents(monkeypatch, tmp_path, wrong_total)["decision"]["decision"] == "ESCALATE"
    mail = "From: vendor@acme.in\nTo: accounts@techcorp.in\nSubject: Payment schedule\nPlease find the schedule."
    assert decide("email", mail, 0.99)["routed_to"] == "Filed"                     # with the model: filed
    ctx = {"text": mail, "category": "email", "confidence": 0.99, "model_unavailable": True}
    DecisionAgent().run(ctx)
    assert ctx["decision"]["decision"] == "ESCALATE" and ctx["decision"]["routed_to"] is None

def test_evaluation_metrics_per_class_and_confusion_matrix():
    from app.ml.evaluate_realworld import class_metrics
    m = class_metrics(["invoice", "invoice", "leave", "email"], ["invoice", "leave", "leave", "unknown"],
                      ["invoice", "leave", "email", "report"])
    assert m["confusion_matrix"] == [[1, 1, 0, 0], [0, 1, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]  # "unknown" = a miss
    inv, lv, em, rp = (m["per_class"][c] for c in ("invoice", "leave", "email", "report"))
    assert (inv["precision"], inv["recall"]) == (1.0, 0.5) and (lv["precision"], lv["recall"]) == (0.5, 1.0)
    assert em == {"precision": 0.0, "recall": 0.0, "f1": 0.0, "support": 1}      # never predicted: no division error
    assert rp["support"] == 0                                                      # absent: left out of the averages
    assert m["macro_precision"] == 0.5 and m["macro_recall"] == 0.5
    assert m["macro_f1"] == round((2 / 3 + 2 / 3 + 0) / 3, 4) and m["averaging"].startswith("macro")
    empty = class_metrics([], [], ["APPROVE", "REJECT", "ESCALATE"])
    assert empty["macro_f1"] == 0.0 and empty["confusion_matrix"] == [[0] * 3] * 3


def test_evaluation_exports_csv_and_metrics_per_set(tmp_path):
    import csv
    import json
    from app.ml.evaluate_realworld import report, write_outputs
    rows = [{"file": "real/a.pdf", "doc_type": "invoice", "expected_decision": "APPROVE", "source": "real",
             "format": "pdf", "why": "", "method": "text", "pred_type": "invoice", "confidence": 0.9,
             "pred_decision": "ESCALATE", "risk": 10, "reasons": "r", "seconds": 0.5},
            {"file": "real/b.pdf", "doc_type": "email", "expected_decision": "ROUTE", "source": "real",
             "format": "pdf", "why": "", "method": "text", "pred_type": "email", "confidence": 0.9,
             "pred_decision": "APPROVE", "risk": 0, "reasons": "r", "seconds": 1.5}]
    m = report(rows, "REAL DOCUMENTS")
    assert m["source"] == "real" and m["documents"] == 2 and m["decision_accuracy"] == 0.5
    assert m["risky"] == 0 and m["risky_wrongly_approved"] == 0
    assert m["seconds_avg"] == 1.0 and m["seconds_p95"] == 1.5
    assert m["decision"]["confusion_matrix"][0] == [1, 0, 1]                     # APPROVE row: 1 right, 1 escalated
    (tmp_path / "realworld_metrics.json").write_text(json.dumps({"holdout": {"documents": 40}}))
    mfile = write_outputs(rows, {"real": m}, tmp_path / "realworld_evaluation.csv")
    saved = json.loads(mfile.read_text())
    assert saved["holdout"] == {"documents": 40} and saved["real"]["documents"] == 2   # other sets kept, not merged
    with open(tmp_path / "realworld_evaluation.csv", newline="") as f:
        out = list(csv.DictReader(f))
    assert [r["correct"] for r in out] == ["False", "True"] and out[1]["expected_lexora"] == "APPROVE"


def test_paper_tables_match_the_result_files():
    """The paper's decision matrix, review load and scan-error counts come from the stored 2,000-document run."""
    from app.ml.paper_analysis import scan_errors, template_decisions
    t = template_decisions()
    assert t["documents"] == 2000 and t["decision_accuracy"] == 0.9935
    assert t["risky"] == 925 and t["risky_wrongly_approved"] == 0
    assert sum(map(sum, t["confusion_matrix"])) == 2000 and t["confusion_matrix"][0][0] == 1064
    e = scan_errors()
    assert e["wrong_scans"] == 13 and sum(e["causes"].values()) == 13


def test_scanned_leave_balance_rows_with_ocr_noise():
    """The leave-balance table as OCR reads it on scans: specks after the title, no DECLARATION heading,
    a 0 read as "()" or "t)", and an entitled cell that lost a digit. A row that does not add up stays unread."""
    from app.utils.field_extractor import extract_leave
    head = "LV-70001\nLeave Type: Sick Leave\nNumber of Days: 2\nLEAVE "
    def bal(table):
        return extract_leave(head + table)[0]["leave_balance"]
    assert bal("BALANCE ; .\nLeave Type Entitled Availed Balance\nCasual Leave 15 3 12\nDECLARATION\n") == 12
    assert bal("BALANCE\nLeave Type Entitled Availed Balance\nSick Leave 8 () 8\nI hereby declare") == 8
    assert bal("BALANCE\nLeave Type Entitled Availed Balance\nSick Leave 11 t) 11\nDECLARATION") == 11
    assert bal("BALANCE\nLeave Type Entitled Availed Balance\nCompensatory Off 1 5 6\nDECLARATION") == 6
    assert bal("BALANCE\nLeave Type Entitled Availed Balance\nSick Leave 9 7 9\nDECLARATION") is None   # does not add up


def test_tamil_questions_and_answers():
    from app.services.assistant.tamil import suggestions_to_tamil, to_english, to_tamil
    assert to_english("நிராகரிக்கப்பட்ட ஆவணங்கள் காட்டு") == "rejected documents show"
    assert to_english("ஏன்?") == "why"
    assert to_english("INV-2025-10482 நிலை").startswith("INV-2025-10482")          # references are kept
    assert to_english("show pending documents") == "show pending documents"          # English is untouched
    out = to_tamil("LV-70105 (leave application) was rejected by the AI agents.\nReasons:\n• Requested 5 days but only 4 days are available")
    assert "நிராகரிக்கப்பட்டது" in out and "• Requested 5 days but only 4 days are available" in out   # rule wording kept
    assert to_tamil("Reason: Amount is above the limit").endswith("Amount is above the limit")
    assert suggestions_to_tamil(["Show pending documents", "Why was LV-70105 rejected?"]) == ["நிலுவை ஆவணங்கள் காட்டு", "LV-70105 ஏன்?"]
