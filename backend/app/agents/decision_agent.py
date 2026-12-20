"""
app/agents/decision_agent.py
Agent 4 - decides the next action from category + confidence + business rules + risk.

Order of checks (spec section 7):
  1. confidence < 0.45          -> ESCALATE  (manual classification)
  2. 0.45 <= confidence < 0.75  -> ESCALATE  (human review)
  3. confidence >= 0.75         -> routine business rules for that document type
       any REJECT rule hit      -> REJECT
       any ESCALATE rule hit    -> ESCALATE
       a field a rule needs is unreadable -> ESCALATE (never approve on missing data)
  4. risk score >= 60 overrides an APPROVE -> ESCALATE
High confidence alone never approves anything: the rules and the risk check must pass too.
E-mails are not "approved"; routine ones are APPROVED with a routing target (Finance, IT ...),
sensitive ones are escalated.
"""
import re

from app.agents.base import Agent, AgentResult
from app.services.policy import Policy, get_policy
from app.utils.field_extractor import extract_fields, parse_date

APPROVE, REJECT, ESCALATE = "APPROVE", "REJECT", "ESCALATE"

EMAIL_ROUTING = {
    "Purchase Request": "Procurement", "Invoice Query": "Finance", "IT Support Request": "IT Support",
    "Leave Notification": "HR (filed)", "Meeting Request": "Filed", "Project Update": "Filed",
    "General": "Filed", "Customer Complaint": None, "Approval Request": None, "Legal Notice": None,
}
REQUIRED = {
    "invoice": {"grand_total": "grand total", "invoice_date": "invoice date", "due_date": "due date"},
    "contract": {"signed_by_both": "signatures", "effective_date": "effective date", "end_date": "end date",
                 "term_months": "contract term"},
    "leave": {"leave_type": "leave type", "num_days": "number of days", "leave_balance": "leave balance",
              "from_date": "from date", "applied_on": "application date"},
    "report": {"report_type": "report type", "reviewed_by": "reviewer line"},
}
NO_BALANCE = {"Maternity Leave", "Paternity Leave", "Bereavement Leave", "Loss of Pay"}
RISK_TERMS = {
    "legal action": (r"legal (notice|proceedings)|breach of|lawsuit|litigation|consumer forum", 25),
    "penalty": (r"penalt|interest @|liquidated damages", 6),
    "unlimited liability": (r"unlimited", 25),
    "urgency": (r"urgent|immediately|within 48 hours|on priority", 8),
}


def rs(x):
    """Rupees with Indian digit grouping: 3066000 -> Rs. 30,66,000"""
    if not isinstance(x, (int, float)):
        return "-"
    s = f"{abs(x):.0f}"
    head, tail, parts = s[:-3], s[-3:], []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return "Rs. " + ",".join(parts + [tail])


# ── business rules per type: each returns [(decision, reason), ...] ─────────────
def invoice_rules(f, S: Policy):
    out = []
    sub, tax, tot = f.get("subtotal"), f.get("tax"), f.get("grand_total")
    if None not in (sub, tax, tot) and abs(sub + tax - tot) > S.invoice_total_tolerance:
        out.append((REJECT, f"Grand total {rs(tot)} does not match subtotal + GST ({rs(sub + tax)})"))
    d, due = parse_date(f.get("invoice_date")), parse_date(f.get("due_date"))
    if d and due and due < d:
        out.append((REJECT, "Due date is earlier than the invoice date"))
    amount = tot if tot is not None else (sub + tax if None not in (sub, tax) else None)
    if amount and amount > S.invoice_auto_approve_limit:
        out.append((ESCALATE, f"Total {rs(amount)} is above the auto-approval limit of {rs(S.invoice_auto_approve_limit)}"))
    if not f.get("po_number"):
        out.append((ESCALATE, "Purchase order number is missing"))
    if not f.get("vendor_gstin"):
        out.append((ESCALATE, "Vendor GSTIN is missing - GST compliance check needed"))
    return out


def contract_rules(f, S: Policy):
    out = []
    if f.get("signed_by_both") is False:
        out.append((REJECT, "Contract is not signed by both parties"))
    s, e = parse_date(f.get("effective_date")), parse_date(f.get("end_date"))
    if s and e and e < s:
        out.append((REJECT, "End date is before the effective date"))
    if "unlimited" in (f.get("liability") or "").lower():
        out.append((ESCALATE, "Unlimited liability clause - legal review required"))
    if (f.get("term_months") or 0) > S.contract_max_term_months:
        out.append((ESCALATE, f"Term of {f['term_months']} months is longer than {S.contract_max_term_months} months"))
    if f.get("annualised_value") is None:
        out.append((ESCALATE, "Could not read the contract value - a person must check it against the limit"))
    elif f["annualised_value"] > S.contract_max_annual_value:
        out.append((ESCALATE, f"Value {rs(f['annualised_value'])} per year is above {rs(S.contract_max_annual_value)}"))
    if not f.get("notice_days"):
        out.append((ESCALATE, "Termination clause is missing or undefined"))
    return out


def leave_rules(f, S: Policy):
    lt, days, bal = f.get("leave_type") or "", f.get("num_days"), f.get("leave_balance")
    if lt in ("Maternity Leave", "Paternity Leave", "Bereavement Leave"):
        return [(ESCALATE, f"{lt} needs HR verification")]
    if lt == "Loss of Pay":
        return [(ESCALATE, "Loss of Pay leave needs manager and payroll approval")]
    out = []
    if days is not None and bal is not None and days > bal:
        out.append((REJECT, f"Requested {days} days but only {bal} days are available"))
    if lt == "Sick Leave" and (days or 0) > S.sick_leave_cert_after_days and f.get("medical_certificate") != "Yes":
        out.append((ESCALATE, f"Sick leave over {S.sick_leave_cert_after_days} days without a medical certificate"))
    a, start = parse_date(f.get("applied_on")), parse_date(f.get("from_date"))
    if a and start and start < a and lt != "Sick Leave":
        out.append((ESCALATE, "Back-dated leave application"))
    if (days or 0) > S.leave_max_auto_days:
        out.append((ESCALATE, f"Leave longer than {S.leave_max_auto_days} days needs manager approval"))
    return out


def report_rules(f, S: Policy):
    out, rt = [], f.get("report_type") or ""
    if f.get("reviewed_by") == "":
        out.append((REJECT, "Reviewer sign-off is missing"))
    if rt == "Incident Report" and f.get("severity") in ("High", "Critical"):
        out.append((ESCALATE, f"{f['severity']} severity incident"))
    if rt == "Internal Audit Report" and (f.get("audit_issues") or 0) >= S.audit_findings_limit:
        out.append((ESCALATE, f"{f['audit_issues']} audit observations need management action"))
    if rt in ("Monthly Sales Report", "Financial Summary Report", "Project Status Report") \
            and f.get("variance_pct") is not None and abs(f["variance_pct"]) > S.report_variance_limit_pct:
        out.append((ESCALATE, f"Variance of {f['variance_pct']:+.1f}% is beyond the {S.report_variance_limit_pct:.0f}% limit"))
    if rt == "Inventory Report" and (f.get("items_to_reorder") or 0) >= S.inventory_reorder_limit:
        out.append((ESCALATE, f"{f['items_to_reorder']} items are below reorder level"))
    if rt == "HR Monthly Report" and (f.get("attrition_pct") or 0) > S.report_attrition_limit_pct:
        out.append((ESCALATE, f"Attrition {f['attrition_pct']}% is above {S.report_attrition_limit_pct:.0f}%"))
    return out


RULES = {"invoice": invoice_rules, "contract": contract_rules, "leave": leave_rules, "report": report_rules}


def missing_required(category, f):
    miss = []
    for k, label in REQUIRED.get(category, {}).items():
        if category == "leave" and k == "leave_balance" and f.get("leave_type") in NO_BALANCE:
            continue
        if f.get(k) is None or (f.get(k) == "" and k != "reviewed_by"):
            miss.append(label)
    return miss


def risk_score(category, f, text, confidence, completeness, proposed, duplicate, S: Policy):
    score, flags = 0, []

    def add(points, flag):
        nonlocal score
        score += points
        flags.append({"flag": flag, "points": points})

    limit = {"invoice": S.invoice_auto_approve_limit, "contract": S.contract_max_annual_value}.get(category)
    amount = f.get("grand_total") or f.get("annualised_value") or 0
    if limit and amount:
        if amount > 5 * limit:
            add(35, f"Very high value ({rs(amount)})")
        elif amount > limit:
            add(25, f"High value ({rs(amount)})")
        elif amount > 0.4 * limit:
            add(8, "Medium value")
    low = (text or "").lower()
    for name, (pat, pts) in RISK_TERMS.items():
        if re.search(pat, low):
            add(pts, f"Mentions {name}")
    if completeness < 0.6:
        add(20, f"Only {completeness:.0%} of key fields could be read")
    elif completeness < 1:
        add(6, "Some key fields missing")
    if confidence < S.high_confidence:
        add(15, f"Uncertain document type ({confidence:.0%})")
    if len(low) < 150:
        add(15, "Very little readable text")
    if category == "contract":
        add(10, "Legal document")
    if category == "invoice" and not f.get("vendor_gstin"):
        add(15, "No vendor GSTIN")
    if category == "leave" and f.get("leave_type") in ("Maternity Leave", "Loss of Pay"):
        add(10, "Payroll impact")
    if category == "report" and f.get("severity") in ("High", "Critical"):
        add(30, f"{f['severity']} incident")
    if duplicate:
        add(30, "Duplicate of an earlier upload")
    if proposed == ESCALATE:
        add(15, "Rules asked for review")
    return min(100, score), flags


def decide(category, text, confidence, duplicate_of=None, policy: Policy | None = None):
    """Pure function given a policy (no database needed) - unit-tested and evaluated on the dataset."""
    S = policy or get_policy()
    fields, reference, completeness = extract_fields(category, text)
    reasons, routed_to = [], None

    if category == "unknown" or confidence < S.low_confidence:
        decision = ESCALATE
        reasons.append(f"Classifier is only {confidence:.0%} sure of the type - manual classification needed")
    elif confidence < S.high_confidence:
        decision = ESCALATE
        reasons.append(f"Medium confidence ({confidence:.0%}) - a person must confirm")
    elif category == "email":
        cat = fields.get("email_category", "General")
        routed_to = EMAIL_ROUTING.get(cat, "Filed")
        if routed_to is None:
            decision = ESCALATE
            reasons.append(f"{cat} - needs a person")
        else:
            decision = APPROVE
            reasons.append(f"{cat} - forwarded to {routed_to}" if routed_to != "Filed" else f"{cat} - informational, filed")
    else:
        hits = RULES[category](fields, S)
        miss = missing_required(category, fields)
        if miss:
            hits.append((ESCALATE, "Could not read: " + ", ".join(miss) + " - a person must check"))
        decision = REJECT if any(d == REJECT for d, _ in hits) else (ESCALATE if hits else APPROVE)
        reasons += [r for _, r in hits] or ["All business rules passed"]

    if duplicate_of:
        reasons.append(f"Same file as document #{duplicate_of}")
        if decision == APPROVE:
            decision = ESCALATE
            reasons = [r for r in reasons if r != "All business rules passed"]   # it no longer passes
    score, flags = risk_score(category, fields, text, confidence, completeness, decision, duplicate_of, S)
    if decision == APPROVE and score >= S.escalation_risk_score:
        decision = ESCALATE
        reasons = [r for r in reasons if r != "All business rules passed"]
        reasons.append(f"Risk score {score} is at or above {S.escalation_risk_score}")
    if re.match(r"^[A-Za-z]{2,3}-", reference or ""):
        reference = re.sub(r"\s+", "", reference).upper()
    return {"decision": decision, "reasons": reasons, "fields": fields, "reference": reference or None,
            "completeness": completeness, "risk_score": score, "risk_flags": flags, "routed_to": routed_to}


# Shown to the uploader and the reviewer: says what happens, not why the model failed (that is in the server log).
MODEL_UNAVAILABLE_REASON = "Automatic classification is unavailable - a person must check this document"


class DecisionAgent(Agent):
    name = "Decision Agent"
    stage = "decision"

    def run(self, ctx):
        r = decide(ctx["category"], ctx["text"], ctx["confidence"], ctx.get("duplicate_of"), ctx.get("policy"))
        db, doc = ctx.get("db"), ctx.get("document")
        if db is not None and doc is not None:
            # approval rules configured in Settings (amount bands, partner, department, document type, switches)
            from app.agents.routing import route
            from app.services.policy import get_policy
            from app.services.rules_service import load_rules
            owner = getattr(doc, "owner", None)
            r = route(r, ctx["category"], r.get("fields") or {}, ctx["text"], load_rules(db),
                      ctx.get("policy") or get_policy(), owner.department_id if owner else None)
        if ctx.get("model_unavailable"):
            # Last step on purpose: without the trained classifier the document type is only a keyword guess, so
            # no rule result (approve, reject, route) may stand. A person decides; routing to a team is cleared.
            r = {**r, "decision": ESCALATE, "routed_to": None,
                 "reasons": [MODEL_UNAVAILABLE_REASON] + [x for x in r["reasons"] if x != MODEL_UNAVAILABLE_REASON]}
        ctx.update(decision=r)
        return AgentResult(f"{r['decision'].title()}: {r['reasons'][0]}",
                           {"decision": r["decision"], "reasons": r["reasons"], "risk_score": r["risk_score"],
                            "completeness": r["completeness"], "routed_to": r["routed_to"]})
