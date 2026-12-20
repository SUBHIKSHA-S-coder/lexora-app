"""
app/ml/evaluate_fields.py
Field-level extraction accuracy: every field Lexora reads, compared with the dataset's ground truth
(dataset/raw/<type>/<type>_ground_truth.csv), per field and per format (pdf / docx / scan).

The document's TRUE type is given to the extractor, so this measures reading only, not classification.

    python -m app.ml.evaluate_fields                  # all 2,000 documents (scans take ~10 minutes: OCR)
    python -m app.ml.evaluate_fields --no-scans       # PDF + DOCX only, about a minute
    python -m app.ml.evaluate_fields --only-scans

Matching:
  - empty truth (e.g. no PO number) is correct only if nothing was read: reading a value that is not there is
    the error that can let a risky document through
  - dates are compared as dates; amounts and numbers within 0.01; yes/no and True/False as booleans
  - a blank sign-off line ("____") counts as empty; a contract with the "missing termination" anomaly has no
    notice period in the document, although the generator's truth file still lists one
  - text ignores case, spacing and trailing punctuation; e-mail "Name <address>" is compared by name;
    jurisdiction "Courts of X" counts as X
"Decision fields" are the ones the policy rules use (app/agents/decision_agent.py); a wrong one can change a
decision, the others only change what is shown.
Writes dataset/processed/field_accuracy.json and field_errors.csv (one row per wrong field).
"""
import argparse
import csv
import json
import re
import time
from collections import defaultdict
from pathlib import Path

from app.config import PROJECT_DIR

RAW = PROJECT_DIR / "dataset" / "raw"
OUT = PROJECT_DIR / "dataset" / "processed"

# extractor field -> ground-truth column
FIELDS = {
    "invoice": {"invoice_no": "invoice_no", "invoice_date": "invoice_date", "due_date": "due_date", "vendor": "vendor",
                "vendor_gstin": "vendor_gstin", "po_number": "po_number", "subtotal": "subtotal", "tax": "tax",
                "grand_total": "grand_total_printed"},
    "contract": {k: k for k in ("contract_no", "agreement_type", "effective_date", "end_date", "party_a", "party_b",
                                "term_months", "notice_days", "value", "payment_frequency", "annualised_value",
                                "liability", "signed_by_both", "jurisdiction")},
    "leave": {k: k for k in ("application_no", "employee_name", "employee_id", "leave_type", "from_date", "to_date",
                             "num_days", "leave_balance", "applied_on", "medical_certificate")},
    "report": {"report_no": "report_no", "report_type": "report_type", "period": "period", "department": "department",
               "prepared_by": "prepared_by", "reviewed_by": "reviewed_by", "severity": "severity"},
    "email": {"message_id": "message_id", "email_category": "email_category", "from": "sender", "to": "recipient",
              "subject": "subject", "date": "date", "priority": "priority", "attachments": "attachments"},
}
DECISION_FIELDS = {
    "invoice": {"invoice_date", "due_date", "po_number", "vendor_gstin", "subtotal", "tax", "grand_total"},
    "contract": {"effective_date", "end_date", "term_months", "notice_days", "annualised_value", "liability",
                 "signed_by_both"},
    "leave": {"leave_type", "from_date", "to_date", "num_days", "leave_balance", "applied_on", "medical_certificate"},
    "report": {"report_type", "reviewed_by", "severity"},
    "email": {"email_category"},
}
DATE_FIELDS = {"invoice_date", "due_date", "effective_date", "end_date", "from_date", "to_date", "applied_on", "date"}
NUMBER_FIELDS = {"subtotal", "tax", "grand_total", "value", "annualised_value", "term_months", "notice_days",
                 "num_days", "leave_balance"}
BOOL_FIELDS = {"signed_by_both", "medical_certificate"}


def _empty(v) -> bool:
    return v is None or (isinstance(v, str) and (v.strip() in ("", "-", "N/A", "None", "nan") or set(v.strip()) == {"_"}))


def _text(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip(" .,;:").casefold()


def _bool(v):
    s = _text(v)
    return True if s in ("true", "yes", "y", "attached") else False if s in ("false", "no", "n", "not attached") else None


def matches(field: str, got, truth: str) -> bool:
    from app.utils.field_extractor import parse_date
    if _empty(truth):
        return _empty(got) or (field in NUMBER_FIELDS and got == 0)
    if _empty(got):
        return False
    if field in DATE_FIELDS:
        a, b = parse_date(str(got)), parse_date(truth)
        return a is not None and a == b
    if field in NUMBER_FIELDS:
        try:
            return abs(float(str(got).replace(",", "")) - float(truth)) <= 0.01
        except ValueError:
            return False
    if field in BOOL_FIELDS:
        return _bool(got) is not None and _bool(got) == _bool(truth)
    g, t = _text(got), _text(truth)
    if field in ("from", "to"):
        g = _text(re.sub(r"<[^>]*>", "", str(got)))
    if field == "jurisdiction":
        g = re.sub(r"^(the )?courts? (of|at|in) ", "", g)
    return g == t


def main():
    from app.agents.extraction_agent import extract_text
    from app.utils.field_extractor import extract_fields

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--no-scans", action="store_true")
    g.add_argument("--only-scans", action="store_true")
    ap.add_argument("--types", nargs="+", choices=list(FIELDS), default=list(FIELDS))
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()

    # (type, field, format) -> [correct, total]
    tally: dict = defaultdict(lambda: [0, 0])
    errors, docs, t0 = [], 0, time.time()
    for dtype in a.types:
        with open(RAW / dtype / f"{dtype}_ground_truth.csv", newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            fmt = "scan" if r["format"] in ("scan", "scanned_image", "png", "jpg") else r["format"]
            if (a.no_scans and fmt == "scan") or (a.only_scans and fmt != "scan"):
                continue
            path = RAW / r["file_path"]
            text, _, _ = extract_text(str(path), path.suffix.lower())
            got = extract_fields(dtype, text)[0]
            docs += 1
            truth = dict(r)
            if r.get("anomaly") == "missing_termination":    # the generator keeps a notice period in the truth file,
                truth["notice_days"] = ""                     # but the document says "to be agreed separately"
            for field, col in FIELDS[dtype].items():
                ok = matches(field, got.get(field), truth.get(col, ""))
                for key in ((dtype, field, fmt), (dtype, field, "all")):
                    tally[key][0] += ok
                    tally[key][1] += 1
                if not ok:
                    errors.append({"file": r["file_path"], "type": dtype, "format": fmt, "field": field,
                                   "decision_field": field in DECISION_FIELDS[dtype],
                                   "expected": r.get(col, ""), "extracted": got.get(field)})
            if docs % 100 == 0:
                print(f"  {docs} documents ({time.time() - t0:.0f}s)")

    def acc(c):
        return round(c[0] / c[1], 4) if c[1] else None

    formats = sorted({k[2] for k in tally if k[2] != "all"})
    result = {"documents": docs, "formats": formats, "by_type": {}}
    print(f"\nField accuracy on {docs} documents (true type given; {'/'.join(formats)})\n")
    for dtype in a.types:
        fields = FIELDS[dtype]
        per = {fld: {fmt: acc(tally[(dtype, fld, fmt)]) for fmt in formats + ["all"]} for fld in fields}
        dec = [tally[(dtype, fld, "all")] for fld in fields if fld in DECISION_FIELDS[dtype]]
        alls = [tally[(dtype, fld, "all")] for fld in fields]
        result["by_type"][dtype] = {
            "fields": per,
            "decision_fields": acc([sum(c[0] for c in dec), sum(c[1] for c in dec)]),
            "all_fields": acc([sum(c[0] for c in alls), sum(c[1] for c in alls)]),
        }
        print(f"{dtype.upper():<9} all fields {result['by_type'][dtype]['all_fields']:.1%}   "
              f"decision fields {result['by_type'][dtype]['decision_fields']:.1%}")
        print(f"  {'field':<20}" + "".join(f"{f:>9}" for f in formats + ["all"]))
        for fld in fields:
            mark = "*" if fld in DECISION_FIELDS[dtype] else " "
            print(f" {mark}{fld:<20}" + "".join(f"{(per[fld][f] or 0):>9.1%}" for f in formats + ["all"]))
        print()
    print("* = used by the decision rules")
    tot_dec = [tally[(t, f, "all")] for t in a.types for f in FIELDS[t] if f in DECISION_FIELDS[t]]
    result["decision_fields_overall"] = acc([sum(c[0] for c in tot_dec), sum(c[1] for c in tot_dec)])
    print(f"Decision fields overall: {result['decision_fields_overall']:.1%}   errors: {len(errors)}")

    a.out.mkdir(parents=True, exist_ok=True)
    suffix = "_scans" if a.only_scans else "_digital" if a.no_scans else ""
    (a.out / f"field_accuracy{suffix}.json").write_text(json.dumps(result, indent=2))
    with open(a.out / f"field_errors{suffix}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["file", "type", "format", "field", "decision_field", "expected", "extracted"])
        w.writeheader()
        w.writerows(errors)
    print(f"Saved {a.out / f'field_accuracy{suffix}.json'} and field_errors{suffix}.csv")


if __name__ == "__main__":
    main()
