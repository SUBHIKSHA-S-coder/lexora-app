"""
app/agents/routing.py
Approval rules, applied after the policy decision (decision_agent.decide). They can only send a document to a
person, raise the approval level it needs, or (when switched off in Settings) stop automatic decisions. They
never approve anything on their own, and a confidence score never approves a document by itself.

    decide()  -> APPROVE / REJECT / ESCALATE + reasons        (policy rules, unchanged)
    route()   -> same, plus: document-type rule, amount band, partner rule, department rule,
                 mandatory review, automatic approval / rejection switches  -> required approval level

Kept free of database code: the rules come in as plain values (RuleSet), so the logic is tested on its own
(tests/test_routing.py) and the template / hand-made evaluations and the retraining gate, which call decide() with
the default policy, are not affected by whatever rules an organisation configures.
"""
import re
from dataclasses import dataclass, field

from app.core.roles import Role, rank

TYPE_LABEL = {"invoice": "Invoice", "contract": "Contract", "report": "Report", "leave": "Leave", "email": "E-mail"}


@dataclass
class RuleSet:
    tiers: list[dict] = field(default_factory=list)          # name, min_amount, max_amount, auto_approve, required_role
    partners: list[dict] = field(default_factory=list)       # name, partner_code, max_auto_amount, required_role, doc_types
    departments: dict = field(default_factory=dict)          # department_id -> {name, max_auto_amount, required_role}
    doctypes: dict = field(default_factory=dict)             # doc_type -> {mode, use_amount_tiers, required_role}
    # only enabled rules are put in a RuleSet (app/services/rules_service.py)


def rs(x: float) -> str:
    """Indian digit grouping: 1250000 -> 'Rs. 12,50,000'."""
    whole, paise = f"{abs(x):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    grouped = (head + "," + tail) if head else tail
    return ("-" if x < 0 else "") + "Rs. " + grouped + ("" if paise == "00" else "." + paise)


def amount_of(category: str, fields: dict) -> float | None:
    """The amount the approval limits apply to: an invoice's grand total, a contract's yearly value."""
    if category == "invoice":
        tot = fields.get("grand_total")
        if tot is None and None not in (fields.get("subtotal"), fields.get("tax")):
            tot = fields["subtotal"] + fields["tax"]
        return tot
    if category == "contract":
        return fields.get("annualised_value")
    return None


def _label(role: str | None) -> str:
    return Role.LABEL.get(role or "", "a reviewer's").lower()


def _partner_matches(rule: dict, category: str, fields: dict, text: str) -> bool:
    if category not in (rule.get("doc_types") or []):
        return False
    code = re.sub(r"\s+", "", rule.get("partner_code") or "").upper()
    if code and len(code) >= 3:
        if code == re.sub(r"\s+", "", fields.get("vendor_gstin") or "").upper():
            return True
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(code) + r"(?![A-Za-z0-9])", text or "", re.I):
            return True
    name = (rule.get("name") or "").strip()
    if len(name) >= 3:
        names = " ".join(str(fields.get(k) or "") for k in ("vendor", "party_a", "party_b"))
        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", names, re.I):
            return True
    return False


def _limit_hit(limit, amount, what: str, role: str) -> tuple[str, str] | None:
    """A rule with a limit: none = always a person; unreadable amount = a person; above the limit = a person."""
    if limit is None:
        return role, f"{what}: every document needs {_label(role)} approval"
    if amount is None:
        return role, f"{what}: the amount could not be read, so {_label(role)} approval is needed"
    if amount > limit:
        return role, f"{what}: {rs(amount)} is above its automatic limit of {rs(limit)}, so {_label(role)} approval is needed"
    return None


def route(result: dict, category: str, fields: dict, text: str, rules: RuleSet, policy,
          department_id: int | None = None) -> dict:
    """Apply the approval rules to a decide() result. Returns a new dict with decision, reasons, required_role
    (the approval level an escalated document needs, None otherwise) and rule_hits."""
    decision, reasons = result["decision"], list(result["reasons"])
    fields = fields or {}
    hits: list[tuple[str | None, str]] = []
    amount = amount_of(category, fields)
    kind = TYPE_LABEL.get(category, category.title())

    dt = rules.doctypes.get(category)
    if dt and dt.get("mode") == "always_review":
        hits.append((dt.get("required_role"), f"{kind} documents always need a person (document-type rule)"))

    use_tiers = policy.amount_tiers_enabled and (dt.get("use_amount_tiers") if dt else category == "invoice")
    if use_tiers:
        if amount is None:
            hits.append((None, "Amount bands apply, but the amount could not be read"))
        else:
            for t in sorted(rules.tiers, key=lambda t: t["min_amount"]):
                if t["min_amount"] <= amount and (t.get("max_amount") is None or amount < t["max_amount"]):
                    if not t.get("auto_approve"):
                        hits.append((t.get("required_role"), f"{rs(amount)} is in the '{t['name']}' amount band, "
                                                             f"which needs {_label(t.get('required_role'))} approval"))
                    break

    for p in rules.partners:
        if _partner_matches(p, category, fields, text):
            hit = _limit_hit(p.get("max_auto_amount"), amount, f"Partner rule for {p['name']}", p["required_role"])
            if hit:
                hits.append(hit)

    d = rules.departments.get(department_id) if department_id is not None else None
    if d:
        hit = _limit_hit(d.get("max_auto_amount"), amount, f"Department rule for {d.get('name', 'this department')}",
                         d["required_role"])
        if hit:
            hits.append(hit)

    if policy.mandatory_review:
        hits.append((None, "Mandatory human review is switched on"))

    if decision == "APPROVE":
        if not hits and not policy.auto_approve_enabled:
            hits.append((None, "Automatic approval is switched off"))
        if hits:
            decision = "ESCALATE"
            reasons = [r for r in reasons if r != "All business rules passed"]
    elif decision == "REJECT" and not policy.auto_reject_enabled:
        decision = "ESCALATE"
        hits.append((None, "Automatic rejection is switched off: a person confirms the rejection"))

    required = None
    if decision == "ESCALATE":
        # The default review level applies when the business rules themselves escalated (a doubtful or risky
        # document) or when no rule named a level. A document escalated only by rules goes to the highest level
        # those rules name: a "manager" amount band really is decided by a manager.
        levels = [r for r, _ in hits if r]
        if result["decision"] != "APPROVE" or any(r is None for r, _ in hits) or not levels:
            levels.append(policy.default_review_role)
        required = max(levels, key=rank)
        for _, why in hits:
            if why not in reasons:
                reasons.append(why)
    return {**result, "decision": decision, "reasons": reasons, "required_role": required,
            "rule_hits": [why for _, why in hits]}
