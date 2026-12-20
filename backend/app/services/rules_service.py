"""
app/services/rules_service.py
Approval rules in the database: amount bands, partner / vendor, department and document-type rules.

  load_rules()      enabled rules as a RuleSet for app/agents/routing.py (cached for a few seconds)
  ensure_defaults() first use: the example amount bands (Rs 10,000 / Rs 50,000) and one neutral rule per
                    document type. The bands only apply once "amount bands" is switched on in the policy, so
                    nothing changes until an administrator decides it should.
  create / update / delete / reset_defaults: validated, audited as "field: old -> new" (Settings history)
Rules that need an approval level nobody holds are refused, so a document can never wait for a person who
does not exist.
"""
import threading
import time

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.agents.routing import RuleSet
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.roles import REVIEW_LEVELS, Role
from app.database.models import (RULE_DOC_TYPES, AmountTier, Department, DepartmentRule, DocTypeRule, PartnerRule,
                                 User)
from app.services.auth_service import audit

MODELS = {"tiers": AmountTier, "partners": PartnerRule, "departments": DepartmentRule, "doctypes": DocTypeRule}
FIELDS = {
    "tiers": ("name", "min_amount", "max_amount", "auto_approve", "required_role", "enabled"),
    "partners": ("name", "partner_code", "max_auto_amount", "required_role", "doc_types", "enabled"),
    "departments": ("department_id", "max_auto_amount", "required_role", "enabled"),
    "doctypes": ("doc_type", "mode", "use_amount_tiers", "required_role", "enabled"),
}
EXAMPLE_TIERS = [
    {"name": "Below Rs 10,000", "min_amount": 0, "max_amount": 10000, "auto_approve": True, "required_role": None},
    {"name": "Rs 10,000 to Rs 50,000", "min_amount": 10000, "max_amount": 50000, "auto_approve": False,
     "required_role": Role.MANAGER},
    {"name": "Above Rs 50,000", "min_amount": 50000, "max_amount": None, "auto_approve": False,
     "required_role": Role.SENIOR_ADMIN},
]
TTL = 5
_cache: tuple[float, RuleSet] | None = None
_lock = threading.Lock()


def invalidate():
    global _cache
    _cache = None


def ensure_defaults(db: Session) -> None:
    changed = False
    if not db.scalar(select(func.count(AmountTier.id))):
        db.add_all(AmountTier(enabled=True, **t) for t in EXAMPLE_TIERS)
        changed = True
    have = set(db.scalars(select(DocTypeRule.doc_type)))
    for t in RULE_DOC_TYPES:
        if t not in have:
            db.add(DocTypeRule(doc_type=t, mode="rules", use_amount_tiers=(t == "invoice"), required_role=None,
                               enabled=True))
            changed = True
    if changed:
        db.commit()
        invalidate()          # the next document must see the new rules, not a cached empty set


def load_rules(db: Session | None = None) -> RuleSet:
    """Enabled rules as plain values. Never raises: if the rules cannot be read, no extra rules apply."""
    global _cache
    now = time.monotonic()
    if _cache and now - _cache[0] < TTL:
        return _cache[1]
    with _lock:
        from app.database.connection import SessionLocal
        own = db is None
        s = db or SessionLocal()
        try:
            rules = RuleSet(
                tiers=[{k: getattr(t, k) for k in FIELDS["tiers"]} for t in s.scalars(
                    select(AmountTier).where(AmountTier.enabled.is_(True)))],
                partners=[{k: getattr(p, k) for k in FIELDS["partners"]} for p in s.scalars(
                    select(PartnerRule).where(PartnerRule.enabled.is_(True)))],
                departments={d.department_id: {"name": d.department.name if d.department else "department",
                                               "max_auto_amount": d.max_auto_amount, "required_role": d.required_role}
                             for d in s.scalars(select(DepartmentRule).where(DepartmentRule.enabled.is_(True))).unique()},
                doctypes={d.doc_type: {"mode": d.mode, "use_amount_tiers": d.use_amount_tiers,
                                       "required_role": d.required_role}
                          for d in s.scalars(select(DocTypeRule).where(DocTypeRule.enabled.is_(True)))},
            )
        except Exception:  # noqa: BLE001 - a missing table (old database) must not stop the workflow
            rules = _cache[1] if _cache else RuleSet()
        finally:
            if own:
                s.close()
        _cache = (now, rules)
        return rules


def as_dict(obj, kind: str) -> dict:
    out = {"id": obj.id, **{k: getattr(obj, k) for k in FIELDS[kind]}, "updated_at": obj.updated_at}
    if kind == "departments":
        out["department_name"] = obj.department.name if obj.department else None
    return out


def list_rules(db: Session) -> dict:
    ensure_defaults(db)
    out = {}
    for kind, model in MODELS.items():
        rows = list(db.scalars(select(model)).unique())
        if kind == "tiers":
            rows.sort(key=lambda t: t.min_amount)
        out[kind] = [as_dict(r, kind) for r in rows]
    return out


def holders(db: Session, level: str) -> int:
    """Active users who can approve at this level."""
    roles = [r for r in REVIEW_LEVELS if Role.RANK[r] >= Role.RANK[level]]
    return db.scalar(select(func.count(User.id)).where(User.role.in_(roles), User.is_active.is_(True))) or 0


def check_level(db: Session, level: str | None) -> None:
    if level is None:
        return
    if level not in REVIEW_LEVELS:
        raise ValidationFailed(f"Unknown approval level '{level}'.", "invalid_level")
    if not holders(db, level):
        raise ValidationFailed(f"Nobody can approve at the {Role.LABEL[level].lower()} level yet: create an active "
                               f"{Role.LABEL[level].lower()} (Administration -> Users, or python -m app.cli create-admin "
                               f"--role {level}) before requiring it.", "no_approver")


def _validate(db: Session, kind: str, v: dict, current_id: int | None = None) -> dict:
    allowed = set(FIELDS[kind])
    unknown = set(v) - allowed
    if unknown:
        raise ValidationFailed(f"Unknown field(s): {', '.join(sorted(unknown))}")
    for k in ("min_amount", "max_amount", "max_auto_amount"):
        if k in v and v[k] is not None:
            try:
                v[k] = float(v[k])
            except (TypeError, ValueError):
                raise ValidationFailed(f"{k.replace('_', ' ')} must be a number.")
            if v[k] < 0:
                raise ValidationFailed(f"{k.replace('_', ' ')} cannot be negative.")
    if kind == "tiers":
        lo, hi = v.get("min_amount"), v.get("max_amount")
        if lo is not None and hi is not None and hi <= lo:
            raise ValidationFailed("The maximum must be above the minimum.")
        if v.get("auto_approve") is False and not v.get("required_role"):
            raise ValidationFailed("A band that is not approved automatically needs an approval level.")
    if kind == "partners":
        if "partner_code" in v:
            v["partner_code"] = (v["partner_code"] or "").strip().upper()
            if len(v["partner_code"]) < 3:
                raise ValidationFailed("The partner ID needs at least 3 characters (e.g. the vendor's GSTIN).")
            dup = db.scalar(select(PartnerRule.id).where(PartnerRule.partner_code == v["partner_code"]))
            if dup and dup != current_id:
                raise Conflict("A rule for this partner ID already exists.", "duplicate_partner")
        if "doc_types" in v:
            types = sorted(set(v["doc_types"] or []))
            if not types or not set(types) <= set(RULE_DOC_TYPES):
                raise ValidationFailed(f"Document types must be some of: {', '.join(RULE_DOC_TYPES)}.")
            v["doc_types"] = types
        if "name" in v and len((v["name"] or "").strip()) < 2:
            raise ValidationFailed("The partner needs a name.")
    if kind == "departments" and "department_id" in v:
        if db.get(Department, v["department_id"]) is None:
            raise NotFound("Department not found.")
        dup = db.scalar(select(DepartmentRule.id).where(DepartmentRule.department_id == v["department_id"]))
        if dup and dup != current_id:
            raise Conflict("This department already has a rule; edit that one.", "duplicate_department")
    if kind == "doctypes":
        if v.get("mode") not in (None, "rules", "always_review"):
            raise ValidationFailed("Mode must be 'rules' or 'always_review'.")
        if "doc_type" in v and v["doc_type"] not in RULE_DOC_TYPES:
            raise ValidationFailed("Unknown document type.")
    if "required_role" in v:
        if kind in ("partners", "departments") and not v["required_role"]:
            raise ValidationFailed("Choose who approves when the limit is exceeded.")
        if v.get("enabled", True):
            check_level(db, v["required_role"])
    return v


def _fmt(x) -> str:
    return "none" if x is None else str(x)


def create(db: Session, kind: str, values: dict, actor: User, ip: str | None = None) -> dict:
    if kind == "doctypes":
        raise Conflict("Each document type has exactly one rule; edit it instead.", "fixed_rules")
    v = _validate(db, kind, dict(values))
    missing = [k for k in FIELDS[kind] if k not in v and k not in ("enabled", "max_amount", "max_auto_amount",
                                                                    "required_role", "auto_approve", "doc_types")]
    if missing:
        raise ValidationFailed(f"Missing: {', '.join(missing)}")
    obj = MODELS[kind](**v)
    db.add(obj)
    db.flush()
    audit(db, actor.id, f"rules.{kind}.create", f"rule_{kind}", obj.id,
          "; ".join(f"{k}: none -> {_fmt(getattr(obj, k))}" for k in FIELDS[kind]), ip)
    db.commit()
    invalidate()
    return as_dict(obj, kind)


def update(db: Session, kind: str, rule_id: int, values: dict, actor: User, ip: str | None = None) -> dict:
    obj = db.get(MODELS[kind], rule_id)
    if obj is None:
        raise NotFound("Rule not found.")
    if kind == "doctypes" and "doc_type" in values and values["doc_type"] != obj.doc_type:
        raise ValidationFailed("The document type of a rule cannot be changed.")
    merged = {k: values.get(k, getattr(obj, k)) for k in FIELDS[kind]}
    _validate(db, kind, {**merged}, current_id=obj.id)                 # the whole rule must stay valid
    v = _validate(db, kind, dict(values), current_id=obj.id) if values else {}
    changes = {k: (getattr(obj, k), val) for k, val in v.items() if getattr(obj, k) != val}
    for k, (_, new) in changes.items():
        setattr(obj, k, new)
    if changes:
        audit(db, actor.id, f"rules.{kind}.update", f"rule_{kind}", obj.id,
              "; ".join(f"{k}: {_fmt(a)} -> {_fmt(b)}" for k, (a, b) in changes.items()), ip)
    db.commit()
    invalidate()
    return as_dict(obj, kind)


def remove(db: Session, kind: str, rule_id: int, actor: User, ip: str | None = None) -> None:
    if kind == "doctypes":
        raise Conflict("Document-type rules cannot be deleted; switch one off or set it to 'rules'.", "fixed_rules")
    obj = db.get(MODELS[kind], rule_id)
    if obj is None:
        raise NotFound("Rule not found.")
    audit(db, actor.id, f"rules.{kind}.delete", f"rule_{kind}", obj.id,
          "; ".join(f"{k}: {_fmt(getattr(obj, k))} -> none" for k in FIELDS[kind]), ip)
    db.delete(obj)
    db.commit()
    invalidate()


def reset_defaults(db: Session, actor: User, ip: str | None = None) -> dict:
    """Back to the shipped examples: the three amount bands, neutral document-type rules, no partner or
    department rules. Recorded in the history with what was removed."""
    counts = {kind: db.scalar(select(func.count(m.id))) or 0 for kind, m in MODELS.items()}
    for m in MODELS.values():
        db.execute(delete(m))
    db.flush()
    audit(db, actor.id, "rules.reset_defaults", "rules", None,
          "; ".join(f"{k}: {n} rule(s) -> defaults" for k, n in counts.items()), ip)
    db.commit()
    ensure_defaults(db)
    invalidate()
    return list_rules(db)
