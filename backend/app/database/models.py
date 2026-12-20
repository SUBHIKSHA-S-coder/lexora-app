"""
app/database/models.py
Lexora relational schema (3NF). 21 tables:

  departments ─┐
  users ───────┼── user_sessions        (refresh tokens, hashed)
               ├── login_history        (every sign-in attempt)
               ├── password_reset_tokens(hashed, single use)
               ├── documents ──┬── workflow_runs ── agent_logs
               │               ├── document_findings (reasons + risk flags)
               │               └── approvals (human decisions)
               ├── notifications
               ├── chat_messages
               ├── audit_logs
               ├── training_examples    (reviewer type corrections/confirmations -> model training queue)
               ├── model_versions       (retrained classifiers: candidate -> gate -> active, kept for rollback)
               └── approval_amount_tiers, partner_rules, department_rules, doctype_rules   (approval rules, 0005)
  app_settings (policy, edited by admins, versioned)

Enumerations are enforced with CHECK constraints, ranges with CHECK constraints,
relationships with foreign keys (ON DELETE rules chosen per relation), lookups with indexes.
"""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, IdMixin, SoftDeleteMixin, TimestampMixin, utcnow


# ── enumerations (single source of truth, also used by CHECK constraints) ──────
from app.core.roles import REVIEW_LEVELS, Role, is_admin, is_reviewer, rank  # noqa: E402,F401 (re-exported)


class DocStatus:
    PENDING = "PENDING"              # stored, waiting for the agents
    UNDER_REVIEW = "UNDER_REVIEW"    # agents are processing it
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ESCALATED = "ESCALATED"          # waiting for an authorised reviewer
    ALL = (PENDING, UNDER_REVIEW, APPROVED, REJECTED, ESCALATED)
    FINAL = {APPROVED, REJECTED}
    OPEN = {PENDING, UNDER_REVIEW, ESCALATED}


DOC_TYPES = ("invoice", "contract", "email", "leave", "report", "unknown")
FINDING_KINDS = ("reason", "risk")


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


# ── organisation & identity ──────────────────────────────────────────────────
class Department(IdMixin, TimestampMixin, Base):
    __tablename__ = "departments"
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str | None] = mapped_column(String(255))

    users: Mapped[list["User"]] = relationship(back_populates="department")


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(_in("role", Role.ALL), name="role_valid"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(180), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=Role.EMPLOYEE, index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(default=None)
    last_login_at: Mapped[datetime | None] = mapped_column(default=None)

    department: Mapped[Department | None] = relationship(back_populates="users", lazy="joined")
    documents: Mapped[list["Document"]] = relationship(back_populates="owner", foreign_keys="Document.user_id")


class UserSession(IdMixin, Base):
    """A signed-in browser. The refresh token lives in an httpOnly cookie; only its SHA-256 is stored."""
    __tablename__ = "user_sessions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    login_id: Mapped[int | None] = mapped_column(ForeignKey("login_history.id", ondelete="SET NULL"))
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(40))

    user: Mapped[User] = relationship(lazy="joined")

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > utcnow()


class LoginHistory(IdMixin, Base):
    """One row per sign-in attempt, successful or not."""
    __tablename__ = "login_history"
    __table_args__ = (
        CheckConstraint(_in("portal", ("admin", "employee")), name="portal_valid"),
        Index("ix_login_history_user_created", "user_id", "created_at"),
    )
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    email: Mapped[str] = mapped_column(String(180), index=True)
    portal: Mapped[str] = mapped_column(String(20))
    success: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(40))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    logout_at: Mapped[datetime | None] = mapped_column(default=None)

    user: Mapped[User | None] = relationship(lazy="joined")


class PasswordResetToken(IdMixin, Base):
    __tablename__ = "password_reset_tokens"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None] = mapped_column(default=None)
    requested_ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


# ── documents & workflow ─────────────────────────────────────────────────────
class Document(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(_in("status", DocStatus.ALL), name="status_valid"),
        CheckConstraint(f"document_type IS NULL OR {_in('document_type', DOC_TYPES)}", name="type_valid"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="risk_range"),
        CheckConstraint("file_size >= 0", name="size_positive"),
        CheckConstraint(f"required_role IS NULL OR {_in('required_role', REVIEW_LEVELS)}", name="required_role_valid"),
        Index("ix_documents_owner_status", "user_id", "status"),
        Index("ix_documents_status_updated", "status", "updated_at"),
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    # approval level an escalated document needs (approval rules, migration 0005); NULL = not escalated
    required_role: Mapped[str | None] = mapped_column(String(20), default=None)
    filename: Mapped[str] = mapped_column(String(255))                     # name shown to people
    storage_key: Mapped[str] = mapped_column(String(80), unique=True)      # random name on disk
    file_ext: Mapped[str] = mapped_column(String(10))
    file_size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    document_type: Mapped[str | None] = mapped_column(String(20), index=True)
    sub_type: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default=DocStatus.PENDING, index=True)
    confidence: Mapped[float | None] = mapped_column(Float)
    reference: Mapped[str | None] = mapped_column(String(80), index=True)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    extraction_method: Mapped[str | None] = mapped_column(String(40))
    fields: Mapped[dict | None] = mapped_column(default=None)               # type-specific business fields
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    routed_to: Mapped[str | None] = mapped_column(String(60))
    assigned_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    version_id: Mapped[int] = mapped_column(Integer, default=1)

    __mapper_args__ = {"version_id_col": version_id}                       # optimistic locking

    owner: Mapped[User] = relationship(back_populates="documents", foreign_keys=[user_id], lazy="joined")
    reviewer: Mapped[User | None] = relationship(foreign_keys=[assigned_reviewer_id])
    runs: Mapped[list["WorkflowRun"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                     passive_deletes=True, order_by="WorkflowRun.id")
    findings: Mapped[list["DocumentFinding"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                             passive_deletes=True,
                                                             order_by="DocumentFinding.position")
    approvals: Mapped[list["Approval"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                       passive_deletes=True, order_by="Approval.id")

    @property
    def decision_reasons(self) -> list[str]:
        return [f.message for f in self.findings if f.kind == "reason"]

    @property
    def risk_flags(self) -> list[dict]:
        return [{"flag": f.message, "points": f.points} for f in self.findings if f.kind == "risk"]

    @property
    def owner_name(self) -> str | None:
        return self.owner.name if self.owner else None

    @property
    def latest_run(self) -> "WorkflowRun | None":
        return self.runs[-1] if self.runs else None


class WorkflowRun(IdMixin, Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"),
        CheckConstraint(f"decision IS NULL OR {_in('decision', DocStatus.ALL)}", name="decision_valid"),
    )
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    current_stage: Mapped[str] = mapped_column(String(30), default="ingestion")
    confidence: Mapped[float | None] = mapped_column(Float)
    decision: Mapped[str | None] = mapped_column(String(20))
    class_scores: Mapped[dict | None] = mapped_column(default=None)        # probability per type
    entities: Mapped[dict | None] = mapped_column(default=None)            # spaCy NER
    field_completeness: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)

    document: Mapped[Document] = relationship(back_populates="runs")
    logs: Mapped[list["AgentLog"]] = relationship(back_populates="run", cascade="all, delete-orphan",
                                                  passive_deletes=True, order_by="AgentLog.id")


class AgentLog(IdMixin, Base):
    __tablename__ = "agent_logs"
    __table_args__ = (CheckConstraint("duration_ms >= 0", name="duration_positive"),)
    workflow_id: Mapped[int] = mapped_column(ForeignKey("workflow_runs.id", ondelete="CASCADE"), index=True)
    agent_name: Mapped[str] = mapped_column(String(40), index=True)
    action: Mapped[str] = mapped_column(String(255))
    output: Mapped[dict | None] = mapped_column(default=None)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    timestamp: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    run: Mapped[WorkflowRun] = relationship(back_populates="logs")


class DocumentFinding(IdMixin, Base):
    """Normalised decision reasons and risk signals (one row each, ordered)."""
    __tablename__ = "document_findings"
    __table_args__ = (
        CheckConstraint(_in("kind", FINDING_KINDS), name="kind_valid"),
        UniqueConstraint("document_id", "kind", "position", name="uq_document_findings_order"),
    )
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("workflow_runs.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(10))
    position: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(String(500))
    points: Mapped[int] = mapped_column(Integer, default=0)

    document: Mapped[Document] = relationship(back_populates="findings")


class Approval(IdMixin, Base):
    __tablename__ = "approvals"
    __table_args__ = (CheckConstraint(_in("decision", ("APPROVED", "REJECTED")), name="decision_valid"),)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    decision: Mapped[str] = mapped_column(String(20))
    comments: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    document: Mapped[Document] = relationship(back_populates="approvals")
    reviewer: Mapped[User] = relationship(lazy="joined")

    @property
    def reviewer_name(self) -> str | None:
        return self.reviewer.name if self.reviewer else None


# ── communication & audit ────────────────────────────────────────────────────
class Notification(IdMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(_in("level", ("info", "success", "warning", "danger")), name="level_valid"),
        Index("ix_notifications_user_unread", "user_id", "is_read"),
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    message: Mapped[str] = mapped_column(String(500))
    level: Mapped[str] = mapped_column(String(20), default="info")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class DocumentEmbedding(IdMixin, Base):
    """Meaning vector of a document for the assistant's semantic search (migration 0003).
    One row per document and embedding model; content_hash tells when the text changed and it must be redone."""
    __tablename__ = "document_embeddings"
    __table_args__ = (UniqueConstraint("document_id", "model", name="uq_document_embeddings_model"),
                      CheckConstraint("dims > 0", name="dims_positive"))
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(80))
    dims: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)          # float32, L2-normalised
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


CHAT_ENGINES = ("rules", "llm")


class ChatMessage(IdMixin, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (CheckConstraint(_in("engine", CHAT_ENGINES), name="engine_valid"),)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message: Mapped[str] = mapped_column(Text)
    response: Mapped[str] = mapped_column(Text)
    # which engine wrote the answer: the language model, or the rule-based fallback (migration 0002)
    engine: Mapped[str] = mapped_column(String(10), default="rules", server_default="rules")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AuditLog(IdMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_type", "entity_id"),)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    request_id: Mapped[str | None] = mapped_column(String(36))
    timestamp: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    user: Mapped[User | None] = relationship(lazy="joined")


class AppSetting(Base):
    """Key/value configuration edited by administrators (approval policy, feature switches)."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict]                                                   # {"value": ...}
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    version_id: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    __mapper_args__ = {"version_id_col": version_id}


# ── approval rules (migration 0005) ──────────────────────────────────────────
# Applied after the policy decision (app/agents/routing.py). They can only send more documents to a person or raise
# the approval level; they never approve on their own. Every rule can be switched off.
RULE_DOC_TYPES = ("invoice", "contract", "report", "leave", "email")


def _role_ok(column: str, nullable: bool = True) -> str:
    rule = _in(column, REVIEW_LEVELS)
    return f"{column} IS NULL OR {rule}" if nullable else rule


class AmountTier(IdMixin, TimestampMixin, Base):
    """Amount band (Rs): min_amount <= amount < max_amount (no max = and above)."""
    __tablename__ = "approval_amount_tiers"
    __table_args__ = (
        CheckConstraint("min_amount >= 0", name="min_positive"),
        CheckConstraint("max_amount IS NULL OR max_amount > min_amount", name="max_above_min"),
        CheckConstraint(_role_ok("required_role"), name="role_valid"),
    )
    name: Mapped[str] = mapped_column(String(80))
    min_amount: Mapped[float] = mapped_column(Float, default=0)
    max_amount: Mapped[float | None] = mapped_column(Float)
    auto_approve: Mapped[bool] = mapped_column(Boolean, default=False)   # eligible if every other rule passes
    required_role: Mapped[str | None] = mapped_column(String(20))        # who approves when not automatic
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class PartnerRule(IdMixin, TimestampMixin, Base):
    """Per vendor / partner. partner_code is matched against the supplier GSTIN, name against the vendor name.
    max_auto_amount NULL = every matching document needs a person."""
    __tablename__ = "partner_rules"
    __table_args__ = (
        CheckConstraint("max_auto_amount IS NULL OR max_auto_amount >= 0", name="max_positive"),
        CheckConstraint(_role_ok("required_role", nullable=False), name="role_valid"),
    )
    name: Mapped[str] = mapped_column(String(120))
    partner_code: Mapped[str] = mapped_column(String(40), unique=True)
    max_auto_amount: Mapped[float | None] = mapped_column(Float)
    required_role: Mapped[str] = mapped_column(String(20), default=Role.MANAGER)
    doc_types: Mapped[list] = mapped_column(default=lambda: ["invoice"])
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class DepartmentRule(IdMixin, TimestampMixin, Base):
    """Per uploader's department. max_auto_amount NULL = every document from it needs a person."""
    __tablename__ = "department_rules"
    __table_args__ = (
        CheckConstraint("max_auto_amount IS NULL OR max_auto_amount >= 0", name="max_positive"),
        CheckConstraint(_role_ok("required_role", nullable=False), name="role_valid"),
    )
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), unique=True)
    max_auto_amount: Mapped[float | None] = mapped_column(Float)
    required_role: Mapped[str] = mapped_column(String(20), default=Role.MANAGER)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    department: Mapped[Department] = relationship(lazy="joined")


class DocTypeRule(IdMixin, TimestampMixin, Base):
    """Per document type: 'rules' = the policy decides (default), 'always_review' = always a person."""
    __tablename__ = "doctype_rules"
    __table_args__ = (
        CheckConstraint(_in("doc_type", RULE_DOC_TYPES), name="type_valid"),
        CheckConstraint(_in("mode", ("rules", "always_review")), name="mode_valid"),
        CheckConstraint(_role_ok("required_role"), name="role_valid"),
    )
    doc_type: Mapped[str] = mapped_column(String(20), unique=True)
    mode: Mapped[str] = mapped_column(String(20), default="rules")
    use_amount_tiers: Mapped[bool] = mapped_column(Boolean, default=False)
    required_role: Mapped[str | None] = mapped_column(String(20))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


# ── learning from reviewers (migration 0004) ─────────────────────────────────
LABEL_TYPES = ("invoice", "contract", "email", "leave", "report")
EXAMPLE_KINDS = ("correction", "confirmation")
EXAMPLE_STATUSES = ("pending", "accepted", "rejected")
VERSION_STATUSES = ("training", "candidate", "failed", "error", "active", "retired")


class ModelVersion(IdMixin, Base):
    """A trained classifier. Files live under DATA_DIR/models/<tag>/ (never in app/ml, which a deploy resets);
    tag 'v0-baseline' is the model shipped in app/ml. Only a version whose gate passed can become active."""
    __tablename__ = "model_versions"
    __table_args__ = (CheckConstraint(_in("status", VERSION_STATUSES), name="status_valid"),)
    tag: Mapped[str] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="training", index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id", ondelete="SET NULL"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    activated_at: Mapped[datetime | None] = mapped_column(default=None)
    activated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    gate_passed: Mapped[bool | None] = mapped_column(Boolean, default=None)
    report: Mapped[dict | None] = mapped_column(default=None)        # training mix, gate checks, example ids
    error: Mapped[str | None] = mapped_column(Text)

    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id], lazy="joined")
    activated_by: Mapped[User | None] = relationship(foreign_keys=[activated_by_id], lazy="joined")


class TrainingExample(IdMixin, Base):
    """A reviewer's view of a document's type, queued for training. Counts only after an admin accepts it
    (another admin, unless the two-person rule is switched off - then it is marked self_accepted).
    text is a masked copy of the document text; it is deleted on rejection and after the retention period."""
    __tablename__ = "training_examples"
    __table_args__ = (
        CheckConstraint(_in("kind", EXAMPLE_KINDS), name="kind_valid"),
        CheckConstraint(_in("status", EXAMPLE_STATUSES), name="status_valid"),
        CheckConstraint(_in("label", LABEL_TYPES), name="label_valid"),
        CheckConstraint("model_confidence IS NULL OR (model_confidence >= 0 AND model_confidence <= 1)",
                        name="confidence_range"),
    )
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    predicted_type: Mapped[str | None] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(20))
    model_confidence: Mapped[float | None] = mapped_column(Float)
    text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    proposed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    proposed_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    self_accepted: Mapped[bool] = mapped_column(Boolean, default=False)
    used_in_version_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id", ondelete="SET NULL"))
    text_purged_at: Mapped[datetime | None] = mapped_column(default=None)

    document: Mapped[Document] = relationship(lazy="joined")
    proposed_by: Mapped[User | None] = relationship(foreign_keys=[proposed_by_id], lazy="joined")
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id], lazy="joined")


ALL_MODELS = [Department, User, UserSession, LoginHistory, PasswordResetToken, Document, WorkflowRun, AgentLog,
              DocumentFinding, Approval, Notification, ChatMessage, AuditLog, AppSetting, DocumentEmbedding,
              ModelVersion, TrainingExample, AmountTier, PartnerRule, DepartmentRule, DocTypeRule]
