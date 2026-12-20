"""
app/services/policy.py
Business policy (confidence bands, money limits, lockout rules ...) stored in the app_settings
table and edited by administrators in Settings. Values are validated with Pydantic before saving,
cached for a few seconds, and every change is written to the audit log.
"""
import threading
import time

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Policy(BaseModel):
    # classification confidence bands
    high_confidence: float = Field(0.75, ge=0.5, le=0.99, description="Rules may decide at or above this confidence")
    low_confidence: float = Field(0.45, ge=0.05, le=0.9, description="Below this, a person classifies the document")
    escalation_risk_score: int = Field(60, ge=10, le=100, description="Risk score that always needs a person")
    review_sla_minutes: int = Field(60, ge=5, le=10080)

    # business rules
    invoice_auto_approve_limit: float = Field(500000, ge=0)
    invoice_total_tolerance: float = Field(1.0, ge=0, le=1000)
    contract_max_term_months: int = Field(36, ge=1, le=240)
    contract_max_annual_value: float = Field(2500000, ge=0)
    leave_max_auto_days: int = Field(10, ge=1, le=365)
    sick_leave_cert_after_days: int = Field(2, ge=0, le=30)
    report_variance_limit_pct: float = Field(15.0, ge=0, le=100)
    report_attrition_limit_pct: float = Field(20.0, ge=0, le=100)
    audit_findings_limit: int = Field(2, ge=1, le=50)
    inventory_reorder_limit: int = Field(3, ge=1, le=100)

    # sign-in security
    max_failed_logins: int = Field(5, ge=3, le=20)
    lockout_minutes: int = Field(15, ge=1, le=1440)
    reset_token_minutes: int = Field(30, ge=5, le=1440)

    # features
    sample_data_tools: bool = Field(False, description="Show 'Process sample files' to administrators")
    allow_self_registration: bool = Field(True, description="Employees may create their own accounts")

    # learning from reviewers
    training_two_person_rule: bool = Field(True, description="A training example must be accepted by another admin "
                                                             "than the one who proposed it")
    training_text_retention_days: int = Field(180, ge=7, le=3650, description="Days a queued example keeps its "
                                                                                "document text before it is deleted")

    # workflow (applied after the policy decision: app/agents/routing.py). The defaults keep today's behaviour.
    auto_approve_enabled: bool = Field(True, description="Documents that pass every rule are approved without a person")
    auto_reject_enabled: bool = Field(True, description="Documents that break a rule are rejected without a person; "
                                                        "off = a person confirms every rejection")
    mandatory_review: bool = Field(False, description="Every document goes to a person, whatever the rules say")
    default_review_role: Literal["manager", "admin", "senior_admin"] = Field(
        "admin", description="Approval level for escalated documents when no approval rule sets one")
    amount_tiers_enabled: bool = Field(False, description="Use the amount bands (Settings -> Approval rules)")
    notify_reviewer_on_escalation: bool = Field(True, description="Notify the assigned reviewer of each escalation")
    notify_owner_on_decision: bool = Field(True, description="Notify the uploader when their document is decided")
    max_upload_mb: int = Field(15, ge=1, le=50, description="Largest file accepted (MB); never above the server limit")
    allowed_formats: list[str] = Field([".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff"],
                                       description="File types accepted for upload")

    @model_validator(mode="after")
    def _formats(self):
        known = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
        fmts = sorted({f.strip().lower() if f.strip().startswith(".") else "." + f.strip().lower()
                       for f in self.allowed_formats if f.strip()})
        if not fmts or not set(fmts) <= known:
            raise ValueError(f"allowed_formats must be a non-empty subset of {', '.join(sorted(known))}")
        self.allowed_formats = fmts
        return self

    @model_validator(mode="after")
    def _bands(self):
        if self.low_confidence >= self.high_confidence:
            raise ValueError("low_confidence must be lower than high_confidence")
        return self


DEFAULTS = Policy()
_cache: tuple[float, Policy] | None = None
_lock = threading.Lock()
TTL_SECONDS = 5


def load_policy(db=None) -> Policy:
    """Policy from the database merged over the defaults (unknown / invalid keys are ignored)."""
    from app.database.connection import SessionLocal   # lazy: agents can run without a database
    from app.repositories.activity import SettingsRepository
    own = db is None
    db = db or SessionLocal()
    try:
        stored = SettingsRepository(db).as_dict()
    finally:
        if own:
            db.close()
    merged = {**DEFAULTS.model_dump(), **{k: v for k, v in stored.items() if k in Policy.model_fields}}
    try:
        return Policy(**merged)
    except ValueError:
        return DEFAULTS


def get_policy() -> Policy:
    """Cached policy for hot paths (agents). Falls back to defaults if the database is unreachable."""
    global _cache
    now = time.monotonic()
    if _cache and now - _cache[0] < TTL_SECONDS:
        return _cache[1]
    with _lock:
        try:
            p = load_policy()
        except Exception:
            p = _cache[1] if _cache else DEFAULTS
        _cache = (now, p)
        return p


def invalidate():
    global _cache
    _cache = None


def reset_policy(db, user_id: int) -> tuple[Policy, dict]:
    """Every setting back to its default. Returns (policy, diff of what changed)."""
    from app.repositories.activity import SettingsRepository
    current = load_policy(db)
    diff = {k: (getattr(current, k), getattr(DEFAULTS, k)) for k in Policy.model_fields
            if getattr(current, k) != getattr(DEFAULTS, k)}
    repo = SettingsRepository(db)
    for row in repo.all():
        if row.key in Policy.model_fields:
            db.delete(row)
    db.flush()
    invalidate()
    return DEFAULTS, diff


def save_policy(db, changes: dict, user_id: int) -> tuple[Policy, dict]:
    """Validate the full merged policy, then upsert only the keys that changed. Returns (policy, diff)."""
    from app.repositories.activity import SettingsRepository
    current = load_policy(db)
    new = Policy(**{**current.model_dump(), **changes})               # raises ValueError when invalid
    diff = {k: (getattr(current, k), getattr(new, k)) for k in changes if getattr(current, k) != getattr(new, k)}
    repo = SettingsRepository(db)
    for k in diff:
        repo.upsert(k, getattr(new, k), user_id)
    invalidate()
    return new, diff
