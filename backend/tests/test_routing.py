"""
Approval rules (app/agents/routing.py), applied after the policy decision. No database needed.
Properties that must always hold:
  - a rule never approves anything: it can only escalate, raise the approval level or stop automatic decisions
  - a rejection stays a rejection unless automatic rejection is switched off
  - the required level is the highest any matching rule asks for (never lower than the default level)
  - with no rules and the default settings, decisions are exactly what decide() said
"""
import pytest

from app.agents.routing import RuleSet, amount_of, route
from app.services.policy import Policy

OK = {"decision": "APPROVE", "reasons": ["All business rules passed"], "risk_score": 5}
INVOICE = {"grand_total": 32000.0, "vendor": "Nimbus Systems", "vendor_gstin": "33AAPFP6612C1ZM"}
TIERS = [
    {"name": "Below Rs 10,000", "min_amount": 0, "max_amount": 10000, "auto_approve": True, "required_role": None},
    {"name": "Rs 10,000 to 50,000", "min_amount": 10000, "max_amount": 50000, "auto_approve": False, "required_role": "manager"},
    {"name": "Above Rs 50,000", "min_amount": 50000, "max_amount": None, "auto_approve": False, "required_role": "senior_admin"},
]
P = Policy()


def r(result=OK, category="invoice", fields=INVOICE, text="", rules=None, policy=P, dept=None):
    return route(result, category, fields, text, rules or RuleSet(), policy, dept)


def test_no_rules_change_nothing():
    for res in (OK, {"decision": "REJECT", "reasons": ["Due date is earlier than the invoice date"]},
                {"decision": "ESCALATE", "reasons": ["Medium confidence (60%) - a person must confirm"]}):
        out = r(res)
        assert out["decision"] == res["decision"] and out["reasons"] == res["reasons"]
    assert r({"decision": "ESCALATE", "reasons": ["x"]})["required_role"] == "admin"   # default level, as before
    assert r(OK)["required_role"] is None


@pytest.mark.parametrize("amount, decision, level", [
    (9999.0, "APPROVE", None), (10000.0, "ESCALATE", "manager"), (49999.0, "ESCALATE", "manager"),
    (50000.0, "ESCALATE", "senior_admin"), (750000.0, "ESCALATE", "senior_admin"),
])
def test_amount_bands(amount, decision, level):
    pol = Policy(amount_tiers_enabled=True, default_review_role="manager")
    out = r(fields={**INVOICE, "grand_total": amount}, rules=RuleSet(tiers=TIERS), policy=pol)
    assert out["decision"] == decision and out["required_role"] == level


def test_amount_bands_are_off_unless_switched_on():
    assert r(fields={**INVOICE, "grand_total": 30000.0}, rules=RuleSet(tiers=TIERS))["decision"] == "APPROVE"


def test_partner_rules_by_gstin_code_or_name():
    small = {"name": "Nimbus Systems", "partner_code": "33AAPFP6612C1ZM", "max_auto_amount": 5000.0,
             "required_role": "manager", "doc_types": ["invoice"]}
    out = r(rules=RuleSet(partners=[small]))                    # 32,000 > 5,000
    assert out["decision"] == "ESCALATE" and out["required_role"] == "manager"  # the rule's own level
    assert any("Partner rule for Nimbus Systems" in x for x in out["reasons"])
    big = {**small, "max_auto_amount": 50000.0}
    assert r(rules=RuleSet(partners=[big]))["decision"] == "APPROVE"
    manual = {**small, "partner_code": "VEND-0042", "max_auto_amount": None}   # all invoices need a person
    assert r(fields={"grand_total": 10.0}, text="Vendor code: VEND-0042", rules=RuleSet(partners=[manual]))["decision"] == "ESCALATE"
    other = {**small, "name": "Orion Datatech", "partner_code": "29ZZZZZ9999Z1Z9"}
    assert r(rules=RuleSet(partners=[other]))["decision"] == "APPROVE"          # not this vendor
    contract_only = {**small, "doc_types": ["contract"]}
    assert r(rules=RuleSet(partners=[contract_only]))["decision"] == "APPROVE"  # not for invoices


def test_department_rules_use_the_uploaders_department():
    rules = RuleSet(departments={7: {"name": "Finance", "max_auto_amount": 20000.0, "required_role": "senior_admin"}})
    out = r(rules=rules, dept=7)
    assert out["decision"] == "ESCALATE" and out["required_role"] == "senior_admin"
    assert r(rules=rules, dept=8)["decision"] == "APPROVE"
    assert r(rules=rules, dept=None)["decision"] == "APPROVE"


def test_document_type_rule_always_review():
    rules = RuleSet(doctypes={"contract": {"mode": "always_review", "use_amount_tiers": False, "required_role": "senior_admin"}})
    out = r(category="contract", fields={"annualised_value": 1000.0}, rules=rules)
    assert out["decision"] == "ESCALATE" and out["required_role"] == "senior_admin"
    assert "All business rules passed" not in out["reasons"]
    assert r(category="leave", fields={}, rules=rules)["decision"] == "APPROVE"


def test_unreadable_amount_never_passes_a_limit():
    rules = RuleSet(departments={1: {"name": "Finance", "max_auto_amount": 1e9, "required_role": "manager"}})
    assert r(fields={"grand_total": None}, rules=rules, dept=1)["decision"] == "ESCALATE"


def test_switches():
    assert r(policy=Policy(auto_approve_enabled=False))["decision"] == "ESCALATE"
    assert r(policy=Policy(mandatory_review=True))["decision"] == "ESCALATE"
    rej = {"decision": "REJECT", "reasons": ["Grand total does not match"]}
    assert r(rej)["decision"] == "REJECT"
    out = r(rej, policy=Policy(auto_reject_enabled=False))
    assert out["decision"] == "ESCALATE" and "Grand total does not match" in out["reasons"]


def test_rules_never_approve_and_a_rejection_wins():
    generous = RuleSet(tiers=[{**t, "auto_approve": True} for t in TIERS],
                       partners=[{"name": "Nimbus Systems", "partner_code": "33AAPFP6612C1ZM", "max_auto_amount": 1e12,
                                  "required_role": "manager", "doc_types": ["invoice"]}])
    pol = Policy(amount_tiers_enabled=True)
    for res in ({"decision": "ESCALATE", "reasons": ["Medium confidence (55%)"]},
                {"decision": "REJECT", "reasons": ["Contract is not signed by both parties"]}):
        assert r(res, rules=generous, policy=pol)["decision"] == res["decision"]


def test_amount_of():
    assert amount_of("invoice", {"grand_total": None, "subtotal": 100.0, "tax": 18.0}) == 118.0
    assert amount_of("contract", {"annualised_value": 2.5e6}) == 2.5e6
    assert amount_of("leave", {"num_days": 3}) is None


def test_rule_level_is_used_but_doubtful_documents_keep_the_default_level():
    pol = Policy(amount_tiers_enabled=True)                                    # default review level: admin
    band = r(fields={**INVOICE, "grand_total": 30000.0}, rules=RuleSet(tiers=TIERS), policy=pol)
    assert band["decision"] == "ESCALATE" and band["required_role"] == "manager"
    risky = r({"decision": "ESCALATE", "reasons": ["Vendor GSTIN is missing"]},
              fields={**INVOICE, "grand_total": 30000.0}, rules=RuleSet(tiers=TIERS), policy=pol)
    assert risky["required_role"] == "admin"                                   # a manager band never lowers it
