"""
app/ml/evaluate_workflow.py
End-to-end check of Extraction -> Classification -> Decision against dataset/labels.csv
(no database needed). Use the numbers in your project report.

    cd backend
    python -m app.ml.evaluate_workflow                    # all files in dataset/raw
    python -m app.ml.evaluate_workflow --no-scans --limit 400
    python -m app.ml.evaluate_workflow --only-scans       # OCR quality: the 665 scanned images
"""
import argparse
import csv
import os
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from app.config import PROJECT_DIR

RAW = PROJECT_DIR / "dataset" / "raw"


def _one(row):
    from app.agents.classification_agent import get_classifier
    from app.agents.decision_agent import decide
    from app.services.policy import DEFAULTS
    from app.agents.extraction_agent import extract_text
    path = RAW / row["file_path"]
    try:
        text, _, _ = extract_text(str(path), path.suffix.lower())
        p = get_classifier().predict(text)
        d = decide(p["category"], text, p["confidence"], policy=DEFAULTS)
        return {**row, "pred_type": p["category"], "confidence": p["confidence"], "pred_decision": d["decision"],
                "risk": d["risk_score"], "reasons": " | ".join(d["reasons"])}
    except Exception as e:  # noqa: BLE001
        return {**row, "pred_type": "error", "confidence": 0, "pred_decision": "ESCALATE", "risk": 0, "reasons": str(e)}


def expected(row):
    # e-mail labels ROUTE / ARCHIVE both mean "handled automatically" (status APPROVED + routed_to)
    return {"ROUTE": "APPROVE", "ARCHIVE": "APPROVE"}.get(row["expected_decision"], row["expected_decision"])


def pct(a, b):
    return f"{a / b * 100 if b else 0:5.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", type=Path, default=RAW / "labels.csv")
    ap.add_argument("--no-scans", action="store_true")
    ap.add_argument("--only-scans", action="store_true", help="scanned images only (OCR accuracy)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--out", type=Path, default=PROJECT_DIR / "dataset" / "processed" / "workflow_evaluation.csv")
    a = ap.parse_args()

    with open(a.labels, newline="") as f:
        rows = list(csv.DictReader(f))
    if a.no_scans:
        rows = [r for r in rows if r["format"] != "scanned_image"]
    if a.only_scans:
        rows = [r for r in rows if r["format"] == "scanned_image"]
    if a.limit:
        random.seed(1)
        rows = random.sample(rows, min(a.limit, len(rows)))
    print(f"Running Extraction -> Classification -> Decision on {len(rows)} documents ...")
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(_one, rows, chunksize=4))

    n = len(res)
    ok_t = sum(r["pred_type"] == r["doc_type"] for r in res)
    ok_d = sum(r["pred_decision"] == expected(r) for r in res)
    risky = [r for r in res if expected(r) != "APPROVE"]
    stopped = sum(r["pred_decision"] != "APPROVE" for r in risky)
    clean = [r for r in res if expected(r) == "APPROVE"]
    print("\n================ RESULTS ================")
    print(f"Classification accuracy        {pct(ok_t, n)}  ({ok_t}/{n})")
    print(f"Decision matches expected      {pct(ok_d, n)}  ({ok_d}/{n})")
    print(f"Risky documents stopped        {pct(stopped, len(risky))}  (rejected or escalated)")
    print(f"Clean documents auto-handled   {pct(sum(r['pred_decision'] == 'APPROVE' for r in clean), len(clean))}")
    by = defaultdict(list)
    for r in res:
        by[r["format"]].append(r)
    print("\nBy format:")
    for k, v in sorted(by.items()):
        print(f"  {k:<14} type {pct(sum(r['pred_type'] == r['doc_type'] for r in v), len(v))}   "
              f"decision {pct(sum(r['pred_decision'] == expected(r) for r in v), len(v))}   n={len(v)}")
    by = defaultdict(list)
    for r in res:
        by[r["doc_type"]].append(r)
    print("\nDecision accuracy by type:")
    for k, v in sorted(by.items()):
        print(f"  {k:<10} {pct(sum(r['pred_decision'] == expected(r) for r in v), len(v))}   n={len(v)}")
    print("\nExpected -> predicted:")
    for (e, p), c in sorted(Counter((expected(r), r["pred_decision"]) for r in res).items()):
        print(f"  {e:<9} -> {p:<9} {c}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        # expected_decision keeps the dataset's own label (ROUTE / ARCHIVE for e-mails); expected_lexora is the
        # same label in Lexora's terms (e-mails that are routed or archived are APPROVED), which is what is scored
        res = [{**r, "expected_lexora": expected(r), "correct": r["pred_decision"] == expected(r)} for r in res]
        w = csv.DictWriter(f, fieldnames=list(res[0]))
        w.writeheader()
        w.writerows(res)
    print(f"\nPer-document results: {a.out}")


if __name__ == "__main__":
    main()
