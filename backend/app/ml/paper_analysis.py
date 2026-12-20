"""
Analyses for the paper's Results section, computed from data already in the repository:

  1. Baselines - the same TF-IDF features and training split, different classifiers (multinomial Naive Bayes,
     linear SVM) plus the keyword scorer used when no model is loaded; tested on the 400-document template split
     and on the 80 hand-made documents.
  2. Decision confusion matrix and human-review load on the 2,000 template documents
     (from dataset/processed/workflow_evaluation.csv, produced by evaluate_workflow).
  3. Threshold sweep of "rules may decide" (high confidence) on the 80 hand-made documents: decision accuracy,
     share sent to a person, risky documents wrongly approved. The template documents are reported too, but
     their confidences are almost all above 0.95, so the threshold barely changes anything there.
  4. Scan error analysis: the wrongly decided scans of the 2,000-document run, grouped by cause.

Usage (from backend/):  python -m app.ml.paper_analysis
Writes dataset/processed/paper_analysis.json and docs/evaluation/paper_tables.md. Uses the default policy and
the shipped model; changes nothing.
"""
import csv
import json
import time
from collections import Counter
from pathlib import Path

from sklearn.metrics import accuracy_score, f1_score

ROOT = Path(__file__).resolve().parents[3]
PROC = ROOT / "dataset" / "processed"
TYPES = ["invoice", "contract", "email", "leave", "report"]
DECISIONS = ["APPROVE", "REJECT", "ESCALATE"]
AUTO = {"ROUTE": "APPROVE", "ARCHIVE": "APPROVE"}


def expected(d: str) -> str:
    return AUTO.get(d, d)


def handmade() -> list[dict]:
    """The 80 hand-made documents (development + held-out) with the text the system extracted from them."""
    return json.loads((PROC / "gate_texts.json").read_text(encoding="utf-8"))


# ── 1. baselines ─────────────────────────────────────────────────────────────
def baselines() -> list[dict]:
    import random

    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.naive_bayes import MultinomialNB
    from sklearn.svm import LinearSVC

    from app.ml.augment import augment
    from app.ml.predict import DocumentClassifier
    from app.ml.train_model import TFIDF, load_base, split_base
    from app.utils.text_preprocessing import clean_text

    texts, labels, _ = load_base()
    tr, te = split_base(labels)
    x, y, rng = [clean_text(texts[i]) for i in tr], [labels[i] for i in tr], random.Random(1)
    for _ in range(2):                                   # the same two noisy copies the shipped model uses
        for i in tr:
            x.append(clean_text(augment(texts[i], rng)))
            y.append(labels[i])
    vec = TfidfVectorizer(**TFIDF)
    X = vec.fit_transform(x)
    hm = handmade()
    sets = {"template_test": ([texts[i] for i in te], [labels[i] for i in te]),
            "handmade": ([r["text"] for r in hm], [r["doc_type"] for r in hm])}
    models = {"Logistic regression (shipped)": LogisticRegression(C=4.0, max_iter=3000, class_weight="balanced"),
              "Multinomial Naive Bayes": MultinomialNB(alpha=0.1),
              "Linear SVM": LinearSVC(C=1.0, class_weight="balanced")}
    out = []
    for name, clf in models.items():
        t0 = time.perf_counter()
        clf.fit(X, y)
        row = {"model": name, "train_seconds": round(time.perf_counter() - t0, 2)}
        for s, (tx, ty) in sets.items():
            pred = clf.predict(vec.transform([clean_text(t) for t in tx]))
            row[s] = {"accuracy": round(accuracy_score(ty, pred), 4),
                      "macro_f1": round(f1_score(ty, pred, average="macro", labels=TYPES, zero_division=0), 4),
                      "n": len(ty)}
        out.append(row)
    kw = DocumentClassifier.__new__(DocumentClassifier)  # keyword scorer only: no trained model
    kw.vectorizer = kw.classifier = None
    kw.config = {}
    row = {"model": "Keyword rules (no training)", "train_seconds": 0.0}
    for s, (tx, ty) in sets.items():
        pred = [kw.predict(t)["category"] for t in tx]
        row[s] = {"accuracy": round(accuracy_score(ty, pred), 4),
                  "macro_f1": round(f1_score(ty, pred, average="macro", labels=TYPES, zero_division=0), 4),
                  "n": len(ty)}
    out.append(row)
    return out


# ── 2. decision matrix and review load on the 2,000 template documents ──────
def template_decisions() -> dict:
    with open(PROC / "workflow_evaluation.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cm = [[sum(expected(r["expected_lexora"]) == a and r["pred_decision"] == b for r in rows) for b in DECISIONS]
          for a in DECISIONS]
    n = len(rows)
    sent = sum(r["pred_decision"] == "ESCALATE" for r in rows)
    should = sum(expected(r["expected_lexora"]) == "ESCALATE" for r in rows)
    risky = [r for r in rows if expected(r["expected_lexora"]) != "APPROVE"]
    by_format = {}
    for fmt in sorted({r["format"] for r in rows}):
        sub = [r for r in rows if r["format"] == fmt]
        by_format[fmt] = {"n": len(sub), "decision_accuracy": round(sum(r["correct"] == "True" for r in sub) / len(sub), 4),
                          "sent_to_person": round(sum(r["pred_decision"] == "ESCALATE" for r in sub) / len(sub), 4)}
    return {"documents": n, "labels": DECISIONS, "confusion_matrix": cm,
            "decision_accuracy": round(sum(r["correct"] == "True" for r in rows) / n, 4),
            "sent_to_person": round(sent / n, 4), "should_go_to_person": round(should / n, 4),
            "decided_automatically": round(1 - sent / n, 4),
            "risky": len(risky), "risky_wrongly_approved": sum(r["pred_decision"] == "APPROVE" for r in risky),
            "confidence_below_0_95": sum(float(r["confidence"]) < 0.95 for r in rows), "by_format": by_format}


# ── 3. threshold sweep ───────────────────────────────────────────────────────
def threshold_sweep(bars=(0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95)) -> list[dict]:
    from app.agents.decision_agent import decide
    from app.ml.predict import get_classifier
    from app.services.policy import DEFAULTS

    clf = get_classifier()
    docs = [(r, clf.predict(r["text"])) for r in handmade()]
    out = []
    for bar in bars:
        pol = DEFAULTS.model_copy(update={"high_confidence": bar, "low_confidence": min(DEFAULTS.low_confidence, bar)})
        res = [(expected(r["expected_decision"]), decide(p["category"], r["text"], p["confidence"], policy=pol)["decision"])
               for r, p in docs]
        risky = [(e, d) for e, d in res if e != "APPROVE"]
        out.append({"high_confidence": bar, "n": len(res),
                    "decision_accuracy": round(sum(e == d for e, d in res) / len(res), 4),
                    "sent_to_person": round(sum(d == "ESCALATE" for _, d in res) / len(res), 4),
                    "clean_decided_automatically": round(sum(d == "APPROVE" for e, d in res if e == "APPROVE") /
                                                         max(1, sum(e == "APPROVE" for e, _ in res)), 4),
                    "risky_wrongly_approved": sum(d == "APPROVE" for _, d in risky)})
    return out


# ── 4. scan errors ───────────────────────────────────────────────────────────
CAUSES = [("Leave balance not read", ("balance",)), ("Supplier GSTIN not read", ("gstin",)),
          ("Amount or total not read", ("total", "amount", "subtotal", "value")),
          ("Date not read", ("date",)), ("Sign-off or signature not read", ("sign",)),
          ("Classifier unsure", ("confidence", "classif", "vocabulary"))]


def scan_errors() -> dict:
    with open(PROC / "workflow_evaluation.csv", newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["format"] == "scanned_image" and r["correct"] != "True"]
    causes = Counter()
    for r in rows:
        reasons = r["reasons"].lower()
        if r["pred_decision"] == "REJECT":               # a misread number made a valid document look invalid
            causes["Number misread, so wrongly rejected"] += 1
            continue
        causes[next((c for c, keys in CAUSES if any(k in reasons for k in keys)), "Other")] += 1
    return {"wrong_scans": len(rows),
            "direction": dict(Counter(f"{expected(r['expected_lexora'])} -> {r['pred_decision']}" for r in rows)),
            "causes": dict(causes.most_common())}


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def tables(res: dict) -> str:
    b, t, s, e = res["baselines"], res["template_decisions"], res["threshold_sweep"], res["scan_errors"]
    L = ["# Paper tables (generated by `python -m app.ml.paper_analysis`)", "",
         "Default policy, shipped model. Each data set is reported separately.", "",
         "## Baselines: same TF-IDF features and training split", "",
         "| Model | Template test split (400): accuracy / macro F1 | Hand-made (80): accuracy / macro F1 | Training time |",
         "|---|---|---|---|"]
    for r in b:
        L.append(f"| {r['model']} | {pct(r['template_test']['accuracy'])} / {r['template_test']['macro_f1']:.3f} | "
                 f"{pct(r['handmade']['accuracy'])} / {r['handmade']['macro_f1']:.3f} | {r['train_seconds']} s |")
    L += ["", f"## Decisions on the 2,000 template documents", "",
          "| Expected \\ Lexora | " + " | ".join(t["labels"]) + " |", "|---|" + "---|" * len(t["labels"])]
    for lab, row in zip(t["labels"], t["confusion_matrix"]):
        L.append(f"| {lab} | " + " | ".join(str(v) for v in row) + " |")
    L += ["", f"Decision accuracy {pct(t['decision_accuracy'])}; decided automatically {pct(t['decided_automatically'])}; "
          f"sent to a person {pct(t['sent_to_person'])} (the data set's own share that should go to a person: "
          f"{pct(t['should_go_to_person'])}); risky documents wrongly approved {t['risky_wrongly_approved']} of {t['risky']}. "
          f"Only {t['confidence_below_0_95']} of {t['documents']} documents had classifier confidence below 0.95.", "",
          "| Format | Documents | Decision accuracy | Sent to a person |", "|---|---|---|---|"]
    for f, v in t["by_format"].items():
        L.append(f"| {f} | {v['n']} | {pct(v['decision_accuracy'])} | {pct(v['sent_to_person'])} |")
    L += ["", "## Threshold sweep on the 80 hand-made documents (\"rules may decide\" bar)", "",
          "| Bar | Decision accuracy | Sent to a person | Clean documents decided automatically | Risky wrongly approved |",
          "|---|---|---|---|---|"]
    for r in s:
        mark = " (default)" if abs(r["high_confidence"] - 0.75) < 1e-9 else ""
        L.append(f"| {r['high_confidence']:.2f}{mark} | {pct(r['decision_accuracy'])} | {pct(r['sent_to_person'])} | "
                 f"{pct(r['clean_decided_automatically'])} | {r['risky_wrongly_approved']} |")
    L += ["", "The lower bar (0.45) only changes what the reviewer is asked (classify vs confirm the type); "
          "documents below the upper bar go to a person either way.", "",
          f"## Wrong decisions on scanned images ({e['wrong_scans']} of the template run)", "",
          "| Cause (first matching reason) | Documents |", "|---|---|"]
    for c, n in e["causes"].items():
        L.append(f"| {c} | {n} |")
    L += ["", "Direction: " + ", ".join(f"{k}: {v}" for k, v in e["direction"].items()), ""]
    return "\n".join(L)


def main():
    res = {"baselines": baselines(), "template_decisions": template_decisions(),
           "threshold_sweep": threshold_sweep(), "scan_errors": scan_errors()}
    (PROC / "paper_analysis.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    out = ROOT / "docs" / "evaluation" / "paper_tables.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(tables(res), encoding="utf-8")
    print(tables(res))
    print(f"\nSaved {PROC / 'paper_analysis.json'} and {out}")


if __name__ == "__main__":
    main()
