"""
app/ml/evaluate_realworld.py
Accuracy on documents that do NOT come from the training templates:
  - source=handmade : 40 messy documents used to find and fix weaknesses (dataset/realworld/make_handmade.py)
  - source=holdout  : 40 more, written before the fixes and never used to tune anything (make_holdout.py);
                      now also the retraining gate's barrier (app/ml/gate.py), so no longer fully unseen
  - source=final    : a third set written by a teammate, never read by the gate (dataset/realworld/final/README.md)
  - source=real     : your own real documents (add rows to dataset/realworld/labels.csv)

Runs the same Extraction -> Classification -> Decision path as the app, with the default policy.
Results are reported per source so development, held-out and real documents are never mixed into one number.

    cd backend
    python -m app.ml.evaluate_realworld
    python -m app.ml.evaluate_realworld --source holdout
    python -m app.ml.evaluate_realworld --source real
"""
import argparse
import csv
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from app.config import PROJECT_DIR

ROOT = PROJECT_DIR / "dataset" / "realworld"
AUTO = {"ROUTE": "APPROVE", "ARCHIVE": "APPROVE"}      # e-mails filed or routed = handled automatically


def run_one(path: Path, row: dict) -> dict:
    from app.agents.classification_agent import get_classifier
    from app.agents.decision_agent import decide
    from app.agents.extraction_agent import extract_text
    from app.services.policy import DEFAULTS
    started = time.perf_counter()
    try:
        text, method, _ = extract_text(str(path), path.suffix.lower())
        p = get_classifier().predict(text)
        d = decide(p["category"], text, p["confidence"], policy=DEFAULTS)
        return {**row, "method": method, "pred_type": p["category"], "confidence": round(p["confidence"], 3),
                "pred_decision": d["decision"], "risk": d["risk_score"], "reasons": " | ".join(d["reasons"]),
                "seconds": round(time.perf_counter() - started, 3)}
    except Exception as e:  # noqa: BLE001
        return {**row, "method": "error", "pred_type": "error", "confidence": 0, "pred_decision": "ESCALATE",
                "risk": 0, "reasons": f"{type(e).__name__}: {e}", "seconds": round(time.perf_counter() - started, 3)}


def class_metrics(truth: list[str], pred: list[str], labels: list[str]) -> dict:
    """Per-class precision / recall / F1, their macro averages and the confusion matrix (rows = truth, columns =
    predicted).

    Averaging: MACRO = the unweighted mean over the classes that occur in the set's truth labels, so a rare class
    counts as much as a common one (computed from unrounded values). A class with no predictions gets precision 0
    (no division by zero); a class absent from the truth labels has support 0 and is left out of the averages.
    A predicted label outside `labels` (e.g. "unknown", "error") counts as a miss for the true class."""
    cm = [[sum(t == a and p == b for t, p in zip(truth, pred)) for b in labels] for a in labels]
    per, raw = {}, {}
    for i, c in enumerate(labels):
        tp = cm[i][i]
        pred_c = sum(p == c for p in pred)
        true_c = sum(t == c for t in truth)
        prec = tp / pred_c if pred_c else 0.0
        rec = tp / true_c if true_c else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        raw[c] = (prec, rec, f1)                                   # unrounded, for the macro averages
        per[c] = {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4), "support": true_c}
    present = [c for c in labels if per[c]["support"]]
    def macro(k: int) -> float:
        return round(sum(raw[c][k] for c in present) / len(present), 4) if present else 0.0
    return {"labels": labels, "per_class": per, "averaging": "macro (unweighted mean over classes present)",
            "macro_precision": macro(0), "macro_recall": macro(1), "macro_f1": macro(2), "confusion_matrix": cm}


def print_metrics(m: dict, what: str):
    print(f"\n{what}: per class (precision / recall / F1, n)")
    print(f"  macro average (unweighted mean over classes present): precision {m['macro_precision']:.3f}  "
          f"recall {m['macro_recall']:.3f}  F1 {m['macro_f1']:.3f}")
    for c in m["labels"]:
        x = m["per_class"][c]
        if x["support"] or any(row[m["labels"].index(c)] for row in m["confusion_matrix"]):
            print(f"  {c:<9} {x['precision']:.3f} / {x['recall']:.3f} / {x['f1']:.3f}   n={x['support']}")
    width = max(9, *(len(c) for c in m["labels"]))
    print(f"  confusion matrix (rows = true, columns = predicted)")
    print("  " + " " * width + "".join(f"{c[:8]:>9}" for c in m["labels"]))
    for c, row in zip(m["labels"], m["confusion_matrix"]):
        print(f"  {c:<{width}}" + "".join(f"{v:>9}" for v in row))


TYPES = ["invoice", "contract", "email", "leave", "report"]
DECISIONS = ["APPROVE", "REJECT", "ESCALATE"]


def pct(a, b):
    return f"{a / b * 100:5.1f}%" if b else "   - "


def report(res: list[dict], title: str) -> dict:
    n = len(res)
    exp = lambda r: AUTO.get(r["expected_decision"], r["expected_decision"])  # noqa: E731
    ok_t = sum(r["pred_type"] == r["doc_type"] for r in res)
    ok_d = sum(r["pred_decision"] == exp(r) for r in res)
    risky = [r for r in res if exp(r) != "APPROVE"]
    clean = [r for r in res if exp(r) == "APPROVE"]
    unsafe = [r for r in risky if r["pred_decision"] == "APPROVE"]
    m = {"source": res[0]["source"] if res else "", "documents": n, "type_accuracy": round(ok_t / n, 4) if n else 0.0,
         "decision_accuracy": round(ok_d / n, 4) if n else 0.0,
         "risky": len(risky), "risky_wrongly_approved": len(unsafe)}
    print(f"\n================ {title} ({n} documents) ================")
    print(f"Document type correct          {pct(ok_t, n)}  ({ok_t}/{n})")
    print(f"Decision correct               {pct(ok_d, n)}  ({ok_d}/{n})")
    print(f"Risky documents stopped        {pct(len(risky) - len(unsafe), len(risky))}  "
          f"({len(unsafe)} risky document(s) wrongly approved)")
    print(f"Clean documents auto-handled   {pct(sum(r['pred_decision'] == 'APPROVE' for r in clean), len(clean))}")
    secs = sorted(float(r.get("seconds") or 0) for r in res)
    if secs:
        # reading + classification + decision per document, on the machine running this script
        m["seconds_avg"] = round(sum(secs) / len(secs), 3)
        m["seconds_p95"] = secs[min(len(secs) - 1, int(len(secs) * 0.95))]
        print(f"Processing time per document   average {m['seconds_avg']:.2f} s, slowest 5% over "
              f"{m['seconds_p95']:.2f} s (this machine)")
    for key, label in (("format", "By format"), ("doc_type", "By type")):
        groups = defaultdict(list)
        for r in res:
            groups[r[key]].append(r)
        print(f"\n{label}:")
        for k, v in sorted(groups.items()):
            print(f"  {k:<9} type {pct(sum(r['pred_type'] == r['doc_type'] for r in v), len(v))}   "
                  f"decision {pct(sum(r['pred_decision'] == exp(r) for r in v), len(v))}   n={len(v)}")
    types = m["type"] = class_metrics([r["doc_type"] for r in res], [r["pred_type"] for r in res], TYPES)
    decs = m["decision"] = class_metrics([exp(r) for r in res], [r["pred_decision"] for r in res],
                                                      DECISIONS)
    print_metrics(types, "Document type")
    print_metrics(decs, "Decision")
    print("\nExpected -> predicted:")
    for (e, p), c in sorted(Counter((exp(r), r["pred_decision"]) for r in res).items()):
        print(f"  {e:<9} -> {p:<9} {c}")
    wrong = [r for r in res if r["pred_decision"] != exp(r) or r["pred_type"] != r["doc_type"]]
    if wrong:
        print("\nMistakes:")
        for r in wrong:
            print(f"  {r['file']:<42} expected {r['doc_type']}/{exp(r)}, got {r['pred_type']}/{r['pred_decision']}"
                  f"  - {r['reasons'][:110]}")
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", type=Path, default=ROOT / "labels.csv")
    ap.add_argument("--source", choices=["handmade", "holdout", "final", "real", "all"], default="all")
    ap.add_argument("--out", type=Path, default=PROJECT_DIR / "dataset" / "processed" / "realworld_evaluation.csv")
    a = ap.parse_args()
    with open(a.labels, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("file")]
    rows = [r for r in rows if a.source == "all" or r["source"] == a.source]
    missing = [r["file"] for r in rows if not (a.labels.parent / r["file"]).exists()]
    if missing:
        print(f"Skipping {len(missing)} file(s) listed in labels.csv but not found: {', '.join(missing[:5])}")
    rows = [r for r in rows if r["file"] not in missing]
    if not rows:
        print("No documents to evaluate.")
        return
    print(f"Evaluating {len(rows)} documents ...")
    res = [run_one(a.labels.parent / r["file"], r) for r in rows]
    metrics = {}
    for src in sorted({r["source"] for r in res}):
        metrics[src] = report([r for r in res if r["source"] == src], f"{src.upper()} DOCUMENTS")  # never merged
    write_outputs(res, metrics, a.out)


def write_outputs(res: list[dict], metrics: dict, out: Path) -> Path:
    """Per-document CSV (one row per document) and per-set metrics JSON next to it. Evaluating one set keeps the
    other sets' saved metrics; the sets are never merged into one number."""
    out.parent.mkdir(parents=True, exist_ok=True)
    # expected_lexora: the label in Lexora's terms (e-mails ROUTE / ARCHIVE = APPROVED), which is what is scored
    res = [{**r, "expected_lexora": AUTO.get(r["expected_decision"], r["expected_decision"]),
            "correct": r["pred_decision"] == AUTO.get(r["expected_decision"], r["expected_decision"])} for r in res]
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0]))
        w.writeheader()
        w.writerows(res)
    mfile = out.with_name("realworld_metrics.json")
    old = json.loads(mfile.read_text()) if mfile.exists() else {}
    mfile.write_text(json.dumps({**old, **metrics}, indent=2))
    print(f"\nPer-document results: {out}\nMetrics per set: {mfile}")
    return mfile


if __name__ == "__main__":
    main()
