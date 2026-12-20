"""
app/ml/gate.py
The checks a retrained classifier must pass before an admin may activate it. Each check compares the
candidate with the version that was serving when training started (the parent); "not worse" is the rule.

  1. test split        the same 400 template documents every version is tested on (never trained on):
                       accuracy may drop by at most 0.5 points
  2. held-back examples 20% of the accepted reviewer examples are kept out of training and used here:
                       accuracy not lower than the parent's (needs >= 5 held-back examples; else informational)
  3. hand-made sets    development + held-out sets (dataset/realworld), full decision path with the default
                       policy: decision accuracy and type accuracy not lower, risky documents approved not higher
  4. off-topic probes  texts that are none of the five types: no more of them confidently classified
  +  what changes      information only: which evaluation documents get a different type
Simulated poisoning (150 invoices relabelled "email") fails check 3: the candidate approves a risky document.
A handful of wrong labels passes - the class cap (retrain.py) keeps them from changing anything - and "what
changes" then shows that the version makes no difference. Note that check 2 alone would REWARD poison: held-back
examples measure agreement with the reviewers, which means something only if the reviewers are right.

Check 3 uses the hand-made sets only as a "must not get worse" barrier, never to choose or tune anything. Even so,
an admin who keeps retraining until the gate passes is selecting on these sets, so they slowly stop being unseen;
the third set (source=final) is never used here and is the one to report. See README "Learning from reviewers".
"""
import json
from pathlib import Path

from app.config import PROJECT_DIR

CACHE = PROJECT_DIR / "dataset" / "processed" / "gate_texts.json"
GATE_SOURCES = ("handmade", "holdout")
TEST_DROP = 0.005

PROBES = {   # none of the five document types
    "recipe": "Chettinad chicken curry. Ingredients: 500 g chicken, 2 onions, 3 tomatoes, 1 tbsp pepper, curry "
              "leaves. Method: roast the spices, add onions and cook for 10 minutes. Serves 4.",
    "news": "Chennai, March 4: Heavy rain lashed several parts of the city on Tuesday, with Nungambakkam recording "
            "8 cm. The weather department has forecast more showers over the next two days.",
    "resume": "CURRICULUM VITAE\nName: Karthik R\nEducation: B.E. Mechanical, PSG College of Technology, 2021\n"
              "Skills: AutoCAD, SolidWorks, Python\nExperience: 2 years at Ashok Leyland as Graduate Engineer Trainee",
    "question paper": "ANNA UNIVERSITY B.E. DEGREE EXAMINATION\nSubject: Engineering Mathematics\nTime: 3 hours  "
                      "Max marks: 100\nPart A - answer all questions (10 x 2 = 20)\n1. Define eigenvalue.",
    "bank statement": "STATEMENT OF ACCOUNT\nAccount holder: S. Meena\nPeriod: 01/02/2025 to 28/02/2025\nOpening "
                      "balance 45,210.00\n03/02 UPI-SWIGGY 412.00 Dr\n05/02 SALARY CREDIT 62,000.00 Cr\nClosing balance 88,940.50",
    "train ticket": "IRCTC E-TICKET\nPNR: 4521873390\nTrain: 12635 Vaigai Express\nFrom: Chennai Egmore To: Madurai Jn\n"
                    "Date of Journey: 14/03/2025\nPassenger: Priya S, 24, F, CNF/S4/32",
    "poem": "The river sleeps beneath the moon, the paddy fields are still; a koel calls across the dark and echoes "
            "on the hill.",
}


def build_cache(path: Path = CACHE) -> int:
    """Extract the text of the gate documents once (OCR is slow). Run again after editing the hand-made sets:
        python -m app.ml.retrain --build-gate-cache"""
    import csv
    from app.agents.extraction_agent import extract_text
    root = PROJECT_DIR / "dataset" / "realworld"
    with open(root / "labels.csv", newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("source") in GATE_SOURCES]
    out = []
    for r in rows:
        p = root / r["file"]
        if p.exists():
            text, _, _ = extract_text(str(p), p.suffix.lower())
            out.append({k: r[k] for k in ("file", "source", "doc_type", "expected_decision")} | {"text": text})
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return len(out)


def load_cache(path: Path = CACHE) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _expected(row) -> str:
    return {"ROUTE": "APPROVE", "ARCHIVE": "APPROVE"}.get(row["expected_decision"], row["expected_decision"])


def handmade_scores(clf, rows: list[dict]) -> dict:
    """Per source: decision accuracy, type accuracy, risky documents approved - the app's own decision path."""
    from app.agents.decision_agent import decide
    from app.services.policy import DEFAULTS
    out = {}
    for src in GATE_SOURCES:
        sub = [r for r in rows if r["source"] == src]
        if not sub:
            continue
        ok_d = ok_t = unsafe = 0
        for r in sub:
            p = clf.predict(r["text"])
            d = decide(p["category"], r["text"], p["confidence"], policy=DEFAULTS)["decision"]
            exp = _expected(r)
            ok_d += d == exp
            ok_t += p["category"] == r["doc_type"]
            unsafe += exp != "APPROVE" and d == "APPROVE"
        out[src] = {"n": len(sub), "decision": round(ok_d / len(sub), 4), "type": round(ok_t / len(sub), 4),
                    "risky_approved": unsafe}
    return out


def accuracy(clf, texts: list[str], labels: list[str]) -> float | None:
    if not texts:
        return None
    return round(sum(clf.predict(t)["category"] == y for t, y in zip(texts, labels)) / len(texts), 4)


def probes_confident(clf, high: float) -> list[str]:
    return [k for k, t in PROBES.items() if clf.predict(t)["confidence"] >= high]


def run(candidate, parent, test_texts, test_labels, held_texts, held_labels) -> dict:
    """Returns {"passed": bool, "checks": [...]} - each check has name, candidate, parent, rule, passed."""
    from app.services.policy import DEFAULTS
    checks = []

    c, p = accuracy(candidate, test_texts, test_labels), accuracy(parent, test_texts, test_labels)
    checks.append({"name": "Test split (400 unseen template documents)", "candidate": c, "parent": p,
                   "rule": f"accuracy may drop by at most {TEST_DROP * 100:g} points", "passed": c >= p - TEST_DROP})

    c, p = accuracy(candidate, held_texts, held_labels), accuracy(parent, held_texts, held_labels)
    enough = len(held_texts) >= 5
    checks.append({"name": f"Held-back reviewer examples ({len(held_texts)}, not used for training)",
                   "candidate": c, "parent": p,
                   "rule": "not lower than the current model" if enough else
                           "fewer than 5 held back - shown for information, not a gate",
                   "passed": (c >= p) if enough else None})

    rows = load_cache()
    if rows:
        cs, ps = handmade_scores(candidate, rows), handmade_scores(parent, rows)
        for src, label in (("handmade", "Hand-made development set"), ("holdout", "Hand-made held-out set")):
            if src not in cs:
                continue
            a, b = cs[src], ps[src]
            ok = a["decision"] >= b["decision"] and a["type"] >= b["type"] and a["risky_approved"] <= b["risky_approved"]
            checks.append({"name": f"{label} ({a['n']} documents, full decision path)", "candidate": a, "parent": b,
                           "rule": "decisions and types not worse; no more risky documents approved", "passed": ok})
    else:
        checks.append({"name": "Hand-made sets", "candidate": None, "parent": None, "passed": False,
                       "rule": f"text cache missing ({CACHE.name}); run: python -m app.ml.retrain --build-gate-cache"})

    # what actually changes (information): a candidate that changes nothing has learnt nothing worth activating
    pool = [(f"test document {i + 1}", t) for i, t in enumerate(test_texts)] + \
           [(r["file"], r["text"]) for r in rows] + [(f"held-back example {i + 1}", t) for i, t in enumerate(held_texts)]
    changed = []
    for name, t in pool:
        a, b = parent.predict(t)["category"], candidate.predict(t)["category"]
        if a != b:
            changed.append(f"{name}: {a} -> {b}")
    checks.append({"name": f"What changes ({len(pool)} evaluation documents)", "candidate": changed[:20],
                   "parent": None, "passed": None,
                   "rule": f"information: {len(changed)} document(s) get a different type than with the current model"
                           + ("; nothing changes, so activating this version would make no difference" if not changed else "")})

    c, p = probes_confident(candidate, DEFAULTS.high_confidence), probes_confident(parent, DEFAULTS.high_confidence)
    checks.append({"name": f"Off-topic probes ({len(PROBES)} texts that are none of the five types)",
                   "candidate": c, "parent": p,
                   "rule": f"no more of them classified with {DEFAULTS.high_confidence:.0%}+ confidence",
                   "passed": len(c) <= len(p)})
    return {"passed": all(ch["passed"] is not False for ch in checks), "checks": checks}
