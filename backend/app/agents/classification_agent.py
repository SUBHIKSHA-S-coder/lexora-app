"""
app/agents/classification_agent.py
Agent 3 - predicts the document category with a confidence (0-1).
It only labels the document; whether it is approved is the Decision Agent's job.
"""
import logging
import re

from app.agents.base import Agent, AgentResult
from app.ml.predict import get_classifier

log = logging.getLogger("lexora.agents")

SUBTYPES = {
    "contract": (r"(SERVICE|VENDOR|NON-DISCLOSURE|MAINTENANCE|CONSULTING|LEASE|SOFTWARE LICENSE|EMPLOYMENT)\s+AGREEMENT",
                 None),
    "leave": (r"(Casual Leave|Sick Leave|Earned Leave|Maternity Leave|Paternity Leave|Loss of Pay|Compensatory Off|"
              r"Bereavement Leave)", ["Casual Leave", "Sick Leave", "Earned Leave", "Maternity Leave",
                                      "Paternity Leave", "Loss of Pay", "Compensatory Off", "Bereavement Leave"]),
    "report": (r"(Monthly Sales|Financial Summary|Project Status|Incident|Internal Audit|Inventory|HR Monthly) Report",
               None),
}


def sub_type(category: str, text: str) -> str | None:
    spec = SUBTYPES.get(category)
    if not spec:
        return None
    m = re.search(spec[0], text, re.I)
    if not m:
        return None
    if spec[1]:
        return next((c for c in spec[1] if c.lower() == m.group(1).lower()), m.group(1))
    return m.group(0).title().replace("Non-Disclosure", "Non-disclosure").replace("Hr ", "HR ")


class ClassificationAgent(Agent):
    name = "Classification Agent"
    stage = "classification"

    def run(self, ctx):
        clf = get_classifier()
        p = clf.predict(ctx["text"])
        if p.get("fallback"):
            # No trained model: the type is a keyword guess. The confidence stays below the live "rules may decide"
            # bar, and model_unavailable makes the Decision Agent escalate whatever the rules say.
            from app.services.policy import get_policy
            bar = (ctx.get("policy") or get_policy()).high_confidence
            p["confidence"] = round(min(p["confidence"], bar - 0.01), 4)
            doc = ctx.get("document")
            log.warning("Trained classifier unavailable (%s): document %s sent to a person", clf.mode,
                        getattr(doc, "id", "?"))
        ctx["model_unavailable"] = bool(p.get("fallback"))
        ctx.update(category=p["category"], confidence=p["confidence"], scores=p["scores"],
                   sub_type=sub_type(p["category"], ctx["text"]))
        top = sorted(p["scores"].items(), key=lambda kv: -kv[1])[:3]
        summary = f"Predicted {p['category']} with {p['confidence']:.0%} confidence ({clf.mode})"
        if p.get("fallback"):
            summary += "; the trained model is not loaded, so a person confirms the type"
        if p.get("out_of_scope"):
            summary += f"; only {p['coverage']:.0%} of the words are known - looks like none of the five types"
        return AgentResult(
            summary,
            {"category": p["category"], "confidence": p["confidence"], "sub_type": ctx["sub_type"],
             "top_scores": dict(top), "model": clf.mode, "vocab_coverage": p.get("coverage"),
             "out_of_scope": p.get("out_of_scope", False), "fallback": p.get("fallback", False)})
