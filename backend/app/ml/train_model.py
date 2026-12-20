"""
app/ml/train_model.py
Train the TF-IDF + Logistic Regression baseline and evaluate it on a SEPARATE test split.

    cd backend
    python -m app.ml.prepare_dataset            # once: raw files -> dataset/processed/training_data.csv
    python -m app.ml.train_model                # train + evaluate + save
    python -m app.ml.train_model --lemmatizer spacy
    python -m app.ml.train_model --augment 0         # without augmentation (for comparison)

Saves to app/ml/:
    vectorizer.pkl      fitted TfidfVectorizer
    classifier.pkl      fitted LogisticRegression
    model_config.json   preprocessing settings (prediction must clean text the same way)
    metrics.json        precision / recall / F1 per class, confusion matrix - measured on the test split only
"""
import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import random

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split

from app.config import PROJECT_DIR, settings
from app.ml.augment import augment
from app.utils.text_preprocessing import clean_text, spacy_available

csv.field_size_limit(10 ** 8)
DATA = PROJECT_DIR / "dataset" / "processed" / "training_data.csv"
MIN_COVERAGE = 0.40   # share of a document's words the model knows; below this it is out of scope (see predict.py)
TFIDF = dict(ngram_range=(1, 2), min_df=2, max_df=0.9, sublinear_tf=True, max_features=30000)


def load_base(path: Path = DATA) -> tuple[list[str], list[str], list[str]]:
    """The 2,000 template documents: texts, labels, formats."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["text"].strip()]
    return [r["text"] for r in rows], [r["label"] for r in rows], [r.get("format", "") for r in rows]


def split_base(labels: list[str], test_size: float = 0.2) -> tuple[list[int], list[int]]:
    """Always the same split (seed 42), so every version is tested on the same 400 unseen documents."""
    idx_tr, idx_te = train_test_split(range(len(labels)), test_size=test_size, stratify=labels, random_state=42)
    return list(idx_tr), list(idx_te)


def fit(texts: list[str], labels: list[str], weights: list[float] | None = None, n_augment: int = 2,
        lemmatizer: str = "simple") -> tuple[TfidfVectorizer, LogisticRegression]:
    """Fit TF-IDF + logistic regression on raw texts. Each text gets n_augment noisy copies with its weight."""
    weights = weights or [1.0] * len(texts)
    x = [clean_text(t, lemmatizer) for t in texts]
    y, w = list(labels), list(weights)
    rng = random.Random(1)
    for _ in range(n_augment):
        for t, lab, wt in zip(texts, labels, weights):
            x.append(clean_text(augment(t, rng), lemmatizer))
            y.append(lab)
            w.append(wt)
    vec = TfidfVectorizer(**TFIDF)
    clf = LogisticRegression(C=4.0, max_iter=3000, class_weight="balanced")
    clf.fit(vec.fit_transform(x), y, sample_weight=w)
    return vec, clf


def evaluate(vec, clf, texts: list[str], labels: list[str], fmts: list[str], lemmatizer: str = "simple") -> dict:
    """Metrics on the test split (raw texts), the same for the shipped model and every retrained version."""
    pred = clf.predict(vec.transform([clean_text(t, lemmatizer) for t in texts]))
    classes = [str(c) for c in clf.classes_]
    rep = classification_report(labels, pred, output_dict=True, zero_division=0)
    per_format = {}
    for fmt in sorted(set(fmts)):
        idx = [i for i, f in enumerate(fmts) if f == fmt]
        per_format[fmt or "unknown"] = round(accuracy_score([labels[i] for i in idx], [pred[i] for i in idx]), 4)
    return {
        "accuracy": round(accuracy_score(labels, pred), 4),
        "macro_f1": round(f1_score(labels, pred, average="macro"), 4),
        "per_class": {c: {k: round(rep[c][k], 4) for k in ("precision", "recall", "f1-score", "support")} for c in classes},
        "per_format_accuracy": per_format, "classes": classes,
        "confusion_matrix": confusion_matrix(labels, pred, labels=classes).tolist(), "test_size": len(texts),
        "lemmatizer": lemmatizer, "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def save(vec, clf, out: Path, config: dict, metrics: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(vec, out / "vectorizer.pkl")
    joblib.dump(clf, out / "classifier.pkl")
    (out / "model_config.json").write_text(json.dumps(config, indent=2))
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))


def model_config(lemmatizer: str, n_augment: int) -> dict:
    return {"lemmatizer": lemmatizer, "augment": n_augment, "min_vocab_coverage": MIN_COVERAGE,
            "tfidf": {**TFIDF, "ngram_range": list(TFIDF["ngram_range"])}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--out", type=Path, default=settings.model_dir)
    ap.add_argument("--lemmatizer", choices=["simple", "spacy"], default="simple")
    ap.add_argument("--test-size", type=float, default=0.2)
    ap.add_argument("--augment", type=int, default=2, help="noisy copies of each training document (0 = off)")
    a = ap.parse_args()

    if a.lemmatizer == "spacy" and not spacy_available():
        sys.exit("spaCy model missing: pip install spacy && python -m spacy download en_core_web_sm")
    if not a.data.exists():
        sys.exit(f"{a.data} not found. Run: python -m app.ml.prepare_dataset")

    texts, labels, fmts = load_base(a.data)
    print(f"Loaded {len(texts)} documents. Cleaning text with the '{a.lemmatizer}' lemmatiser ...")
    idx_tr, idx_te = split_base(labels, a.test_size)
    if a.augment:                                      # training split only - the test split is never augmented
        print(f"Augmenting the training split: {len(idx_tr)} documents + {len(idx_tr) * a.augment} noisy copies")
    vec, clf = fit([texts[i] for i in idx_tr], [labels[i] for i in idx_tr], n_augment=a.augment,
                   lemmatizer=a.lemmatizer)
    y_te, f_te = [labels[i] for i in idx_te], [fmts[i] for i in idx_te]
    metrics = evaluate(vec, clf, [texts[i] for i in idx_te], y_te, f_te, a.lemmatizer) | {
        "train_size": len(idx_tr), "augmented_copies": len(idx_tr) * a.augment}
    pred = clf.predict(vec.transform([clean_text(texts[i], a.lemmatizer) for i in idx_te]))
    classes, cm, per_format = metrics["classes"], metrics["confusion_matrix"], metrics["per_format_accuracy"]

    print("\nTest-set results (the model never saw these documents):")
    print(classification_report(y_te, pred, zero_division=0))
    print("Confusion matrix (rows = true, columns = predicted):", classes)
    for c, row in zip(classes, cm):
        print(f"  {c:<9}", row)
    print("Accuracy by format:", per_format)

    save(vec, clf, a.out, model_config(a.lemmatizer, a.augment), metrics)
    print(f"\nSaved vectorizer.pkl, classifier.pkl, model_config.json, metrics.json to {a.out}")


if __name__ == "__main__":
    main()
