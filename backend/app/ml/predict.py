"""
app/ml/predict.py
Loads vectorizer.pkl + classifier.pkl (+ model_config.json with the preprocessing
settings used in training) and predicts a document category with a probability.
If no trained model is present it falls back to keyword scoring, so the app still runs.
"""
import json
import logging
import math
import re
import threading
import time
from pathlib import Path

import joblib

from app.config import settings
from app.ml import registry
from app.utils.text_preprocessing import clean_text

log = logging.getLogger(__name__)
DOC_TYPES = ["contract", "email", "invoice", "leave", "report"]

KEYWORDS = {
    "invoice": ["invoice", "gstin", "grand total", "sub total", "hsn", "due date", "bill to", "cgst", "sgst",
                "igst", "payment terms", "po number"],
    "contract": ["agreement", "party a", "party b", "termination", "liability", "jurisdiction", "governing law",
                 "confidentiality", "effective date", "renewal"],
    "email": ["from:", "to:", "subject:", "cc:", "regards", "message-id", "attachments", "dear ", "thanks"],
    "leave": ["leave", "employee id", "reporting manager", "leave balance", "from date", "to date",
              "number of days", "medical certificate"],
    "report": ["report", "executive summary", "recommendations", "period", "prepared by", "reviewed by",
               "variance", "findings", "milestone", "incident"],
}


FALLBACK_MAX_CONFIDENCE = 0.60   # between the default 0.45 and 0.75 bands: a person confirms the type


class DocumentClassifier:
    def __init__(self, model_dir: Path | None = None):
        self.model_dir = Path(model_dir or settings.model_dir)
        self.vectorizer = None
        self.classifier = None
        self.config: dict = {}
        self.load()

    def load(self) -> bool:
        v, c = self.model_dir / "vectorizer.pkl", self.model_dir / "classifier.pkl"
        if not (v.exists() and c.exists()):
            log.warning("No trained model in %s - using keyword fallback. Run app/ml/train_model.py.", self.model_dir)
            self.vectorizer = self.classifier = None
            return False
        try:
            vec, clf = joblib.load(v), joblib.load(c)
            if not (hasattr(vec, "transform") and hasattr(clf, "predict_proba") and hasattr(clf, "classes_")):
                raise TypeError(f"not a fitted vectorizer / classifier ({type(vec).__name__}, {type(clf).__name__})")
            self.vectorizer, self.classifier = vec, clf
            cfg = self.model_dir / "model_config.json"
            self.config = json.loads(cfg.read_text()) if cfg.exists() else {}
            return True
        except Exception as e:  # e.g. pickled with another scikit-learn version
            log.error("Could not load the model (%s). Retrain with app/ml/train_model.py. Using keyword fallback.", e)
            self.vectorizer = self.classifier = None
            return False

    @property
    def available(self) -> bool:
        """True only when the trained model is loaded; otherwise every document goes to a person."""
        return self.classifier is not None

    @property
    def mode(self) -> str:
        return "TF-IDF + Logistic Regression" if self.classifier is not None else "Keyword fallback"

    def _keywords(self, text: str) -> dict[str, float]:
        low = text.lower()
        raw = {t: sum(low.count(k) for k in kws) for t, kws in KEYWORDS.items()}
        if re.search(r"tax invoice|\binvoice no", low): raw["invoice"] += 6
        if re.search(r"\bagreement\b", low[:300]): raw["contract"] += 6
        if re.search(r"^\s*from:.*\n.*to:", low, re.M): raw["email"] += 6
        if "leave application" in low: raw["leave"] += 6
        if re.search(r"report\s*(no|type)", low): raw["report"] += 6
        mx = max(raw.values())
        exp = {k: math.exp((v - mx) / 3.0) for k, v in raw.items()}
        tot = sum(exp.values())
        return {k: round(v / tot, 4) for k, v in exp.items()}

    def predict(self, text: str) -> dict:
        """-> {"category", "confidence" (0-1), "scores": {type: prob}}"""
        if not text or len(text.strip()) < 15:
            return {"category": "unknown", "confidence": 0.0, "scores": {}}
        coverage = None
        if self.classifier is not None:
            cleaned = clean_text(text, self.config.get("lemmatizer", "simple"))
            x = self.vectorizer.transform([cleaned])
            probs = self.classifier.predict_proba(x)[0]
            scores = {str(c): round(float(p), 4) for c, p in zip(self.classifier.classes_, probs)}
            coverage = self.coverage(cleaned)
        else:
            scores = self._keywords(text)
        best = max(scores, key=scores.get)
        confidence = scores[best]
        fallback = self.classifier is None
        if fallback:
            # The trained model is missing or failed to load. Keyword scores reach 0.99 on ordinary documents,
            # which would let the rules approve without the model, so the confidence is capped inside the
            # "a person confirms" band: nothing is decided automatically until the model is back.
            confidence = round(min(confidence, FALLBACK_MAX_CONFIDENCE), 4)
        min_cov = self.config.get("min_vocab_coverage", 0.40)
        out_of_scope = coverage is not None and coverage < min_cov
        if out_of_scope:
            # Mostly words the model never saw (a recipe, a train ticket): a high probability here comes from one
            # or two stray words ("curry leaves" -> "leave"), so it is not trusted and a person classifies it.
            confidence = round(min(confidence, coverage), 4)
        return {"category": best, "confidence": confidence, "scores": scores, "coverage": coverage,
                "out_of_scope": out_of_scope, "fallback": fallback}

    def coverage(self, cleaned: str) -> float:
        """Share of the document's words that are in the model's vocabulary (0-1)."""
        vocab = self.vectorizer.vocabulary_
        toks = cleaned.split()
        return round(sum(t in vocab for t in toks) / len(toks), 3) if toks else 0.0

    def metrics(self) -> dict:
        p = self.model_dir / "metrics.json"
        return json.loads(p.read_text()) if p.exists() else {}


_instance: DocumentClassifier | None = None
_state = {"tag": None, "mtime": None, "checked": 0.0}
_lock = threading.Lock()
RELOAD_SECONDS = 5


def get_classifier() -> DocumentClassifier:
    """The serving classifier. Every few seconds the version pointer (DATA_DIR/models/active.json) is checked,
    so activating or rolling back a version reaches every worker without a restart (app/ml/registry.py)."""
    global _instance
    now = time.monotonic()
    if _instance is not None and now - _state["checked"] < RELOAD_SECONDS:
        return _instance
    with _lock:
        _state["checked"] = now
        mtime = registry.pointer_mtime()
        if _instance is not None and mtime == _state["mtime"]:
            return _instance
        _state["mtime"] = mtime
        tag = registry.read_pointer()
        if _instance is None or tag != _state["tag"]:
            clf = DocumentClassifier(registry.version_dir(tag))
            if clf.classifier is None and tag != registry.BASELINE:
                log.error("Model %s could not be loaded; serving the baseline instead.", tag)
                tag, clf = registry.BASELINE, DocumentClassifier(registry.version_dir(registry.BASELINE))
            _instance, _state["tag"] = clf, tag
            log.info("Classifier version %s loaded (%s).", tag, clf.mode)
        return _instance


def active_tag() -> str:
    get_classifier()
    return _state["tag"] or registry.BASELINE
