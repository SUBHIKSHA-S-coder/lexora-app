"""
app/ml/retrain.py
Train a candidate classifier from the 2,000 template documents plus the accepted reviewer examples, then run
the gate (app/ml/gate.py). Runs as its own process so the web server is not slowed down:

    python -m app.ml.retrain                    # create a version and train it (command line)
    python -m app.ml.retrain --version-id 7     # train a version the API created (what the Retrain button runs)
    python -m app.ml.retrain --build-gate-cache # re-extract the hand-made gate documents' text after editing them

The result is a CANDIDATE in DATA_DIR/models/<tag>/. It is never activated here; an admin does that after
reading the gate report, and only if the gate passed.

Training mix (selection bias): confirmations come only from documents the model was unsure about, and nobody
reviews auto-approved documents, so reviewer examples are a skewed sample. They are therefore a small, capped
addition to the balanced base set: each example counts EXAMPLE_WEIGHT times, but all examples of one type
together may weigh at most CLASS_CAP of that type's base documents; above that their weight is scaled down.
"""
import argparse
import hashlib
import logging
import sys
import traceback
from collections import Counter

log = logging.getLogger("lexora.retrain")
EXAMPLE_WEIGHT = 2.0
CLASS_CAP = 0.25        # examples of a type may weigh up to 25% of that type's base training documents
MIN_FOR_HOLDBACK = 5    # with fewer accepted examples, all are used for training


def held_back(example_id: int) -> bool:
    """1 in 5 examples is kept out of training to test the candidate on. Fixed per example, so an example
    is on the same side in every retrain and never leaks from the test side into a later training run."""
    return hashlib.sha256(f"lexora-holdback-{example_id}".encode()).digest()[0] % 5 == 0


def example_weights(base_counts: Counter, ex_counts: Counter) -> tuple[dict, dict]:
    """Weight per example for each type, and the resulting mix (for the report)."""
    weights, mix = {}, {}
    for label in sorted(set(base_counts) | set(ex_counts)):
        n, k = base_counts.get(label, 0), ex_counts.get(label, 0)
        w = min(EXAMPLE_WEIGHT, CLASS_CAP * n / k) if k else 0.0
        weights[label] = round(w, 4)
        mix[label] = {"base_documents": n, "examples": k, "weight_each": round(w, 3),
                      "examples_share": round(k * w / (n + k * w), 4) if n + k * w else 0.0,
                      "capped": bool(k and w < EXAMPLE_WEIGHT)}
    return weights, mix


def train(db, version) -> None:
    """Fill in a 'training' version: files, report, gate result, status candidate/failed."""
    from sqlalchemy import select
    from app.database.base import utcnow
    from app.database.models import ModelVersion, TrainingExample
    from app.ml import gate, registry
    from app.ml.predict import DocumentClassifier
    from app.ml.train_model import evaluate, fit, load_base, model_config, save, split_base
    from app.services.training_service import purge_expired

    purged = purge_expired(db)
    parent = db.get(ModelVersion, version.parent_id) if version.parent_id else None
    parent_tag = parent.tag if parent else registry.read_pointer()

    texts, labels, fmts = load_base()
    idx_tr, idx_te = split_base(labels)
    examples = list(db.scalars(select(TrainingExample).where(TrainingExample.status == "accepted",
                                                             TrainingExample.text.is_not(None))
                               .order_by(TrainingExample.id)).unique())
    if len(examples) >= MIN_FOR_HOLDBACK:
        train_ex = [e for e in examples if not held_back(e.id)]
        held_ex = [e for e in examples if held_back(e.id)]
    else:
        train_ex, held_ex = examples, []

    base_counts = Counter(labels[i] for i in idx_tr)
    weights, mix = example_weights(base_counts, Counter(e.label for e in train_ex))
    lemmatizer, n_aug = "simple", 2
    vec, clf = fit([texts[i] for i in idx_tr] + [e.text for e in train_ex],
                   [labels[i] for i in idx_tr] + [e.label for e in train_ex],
                   [1.0] * len(idx_tr) + [weights[e.label] for e in train_ex], n_augment=n_aug, lemmatizer=lemmatizer)

    out = registry.version_dir(version.tag)
    test_texts, test_labels = [texts[i] for i in idx_te], [labels[i] for i in idx_te]
    metrics = evaluate(vec, clf, test_texts, test_labels, [fmts[i] for i in idx_te], lemmatizer) | {
        "train_size": len(idx_tr), "examples_used": len(train_ex), "augmented_copies": (len(idx_tr) + len(train_ex)) * n_aug,
        "version": version.tag}
    save(vec, clf, out, model_config(lemmatizer, n_aug), metrics)

    candidate = DocumentClassifier(out)
    current = DocumentClassifier(registry.version_dir(parent_tag))
    result = gate.run(candidate, current, test_texts, test_labels, [e.text for e in held_ex], [e.label for e in held_ex])
    # examples that contradict a confident prediction of the current model: the most valuable corrections if
    # they are right, and the cheapest poisoning if they are wrong - listed so the admin looks at them again
    contradicting = []
    for e in train_ex + held_ex:
        p = current.predict(e.text)
        if p["category"] != e.label and p["confidence"] >= 0.9:
            contradicting.append({"example_id": e.id, "document_id": e.document_id, "label": e.label,
                                  "model_says": p["category"], "model_confidence": p["confidence"]})
    warnings = []
    if contradicting:
        warnings.append(f"{len(contradicting)} example(s) give a different type than the current model predicts "
                        f"with 90%+ confidence. Check that these labels are right before activating.")
    if any(m["capped"] for m in mix.values()):
        warnings.append("Examples of some types were capped at 25% of that type's base weight (see training mix).")
    version.report = {
        "warnings": warnings, "contradicting_examples": contradicting[:50],
        "parent": parent_tag, "test_metrics": metrics, "training_mix": mix, "gate": result,
        "examples": {"accepted": len(examples), "trained_on": len(train_ex), "held_back": len(held_ex),
                     "corrections": sum(e.kind == "correction" for e in train_ex),
                     "confirmations": sum(e.kind == "confirmation" for e in train_ex),
                     "self_accepted": sum(e.self_accepted for e in train_ex), "texts_purged_before_training": purged},
        "example_ids_train": [e.id for e in train_ex], "example_ids_held_back": [e.id for e in held_ex],
    }
    version.gate_passed = result["passed"]
    version.status = "candidate" if result["passed"] else "failed"
    version.finished_at = utcnow()
    db.commit()


def run(version_id: int) -> None:
    """Train one version; any error is stored on the version instead of crashing silently."""
    from app.database.base import utcnow
    from app.database.connection import SessionLocal
    from app.database.models import ModelVersion
    with SessionLocal() as db:
        v = db.get(ModelVersion, version_id)
        if v is None or v.status != "training":
            log.error("Version %s is not waiting to be trained.", version_id)
            return
        try:
            train(db, v)
            log.info("Version %s finished: %s", v.tag, v.status)
        except Exception as e:  # noqa: BLE001
            db.rollback()
            v = db.get(ModelVersion, version_id)
            v.status, v.error, v.finished_at = "error", f"{type(e).__name__}: {e}", utcnow()
            db.commit()
            log.error("Training %s failed:\n%s", v.tag, traceback.format_exc())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version-id", type=int)
    ap.add_argument("--build-gate-cache", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if a.build_gate_cache:
        from app.ml.gate import build_cache
        print(f"Cached the text of {build_cache()} gate documents.")
        return
    if a.version_id is None:
        from app.database.connection import SessionLocal
        from app.services.model_service import create_version
        with SessionLocal() as db:
            a.version_id = create_version(db, None).id
    run(a.version_id)
    from app.database.connection import SessionLocal
    from app.database.models import ModelVersion
    with SessionLocal() as db:
        v = db.get(ModelVersion, a.version_id)
        print(f"{v.tag}: {v.status}" + (f" - {v.error}" if v.error else ""))
        for ch in (v.report or {}).get("gate", {}).get("checks", []):
            mark = {True: "PASS", False: "FAIL", None: "info"}[ch["passed"]]
            print(f"  [{mark}] {ch['name']}: candidate {ch['candidate']} / current {ch['parent']} ({ch['rule']})")
        if v.status == "candidate":
            print("Activate it from Settings -> Model after reading the report.")
    sys.exit(0 if v.status in ("candidate", "failed") else 1)


if __name__ == "__main__":
    main()
