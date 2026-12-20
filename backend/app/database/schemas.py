"""
app/database/schemas.py
Pydantic request / response models. Input is validated here before it reaches a service:
lengths, formats, enumerations and password strength. Datetimes are serialised as UTC ISO-8601.
"""
from datetime import datetime, timezone
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import (BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, StringConstraints, field_validator, model_validator)

T = TypeVar("T")


def _as_utc(dt: datetime | None):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


UTC = Annotated[datetime, PlainSerializer(_as_utc, return_type=str)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
RoleT = Literal["admin", "employee", "manager", "senior_admin"]


def _strong(v: str) -> str:
    if len(v) < 8:
        raise ValueError("Use at least 8 characters")
    if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
        raise ValueError("Use at least one letter and one number")
    if v.strip() != v:
        raise ValueError("Passwords cannot start or end with a space")
    return v


Password = Annotated[str, Field(min_length=8, max_length=128)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PageOut(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


def page_out(page, schema) -> dict:
    return {"items": [schema.model_validate(x) for x in page.items], "total": page.total, "page": page.page,
            "page_size": page.page_size, "pages": page.pages}


# ── auth & users ─────────────────────────────────────────────────────────────
class RegisterIn(BaseModel):
    name: Name
    email: EmailStr
    password: Password
    department: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    confirm_password: str | None = None

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, v):
        return _strong(v)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.confirm_password is not None and self.confirm_password != self.password:
            raise ValueError("Passwords do not match.")
        return self


class AdminCreateUserIn(RegisterIn):
    role: RoleT = "employee"
    department_id: int | None = None


class UserUpdateIn(BaseModel):
    name: Name | None = None
    role: RoleT | None = None
    department_id: int | None = Field(default=0, description="0 = leave unchanged, null = no department")


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]
    # Optional: when omitted (the unified sign-in page) the user's own role decides the dashboard.
    portal: Literal["admin", "employee"] | None = None


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: Annotated[str, Field(min_length=20, max_length=200)]
    new_password: Password

    @field_validator("new_password")
    @classmethod
    def check_new_password_strength(cls, v):
        return _strong(v)


class PasswordChangeIn(BaseModel):
    current_password: Annotated[str, Field(min_length=1, max_length=128)]
    new_password: Password

    @field_validator("new_password")
    @classmethod
    def check_new_password_strength(cls, v):
        return _strong(v)


class AdminSetPasswordIn(BaseModel):
    new_password: Password

    @field_validator("new_password")
    @classmethod
    def check_new_password_strength(cls, v):
        return _strong(v)


class UserStatusIn(BaseModel):
    is_active: bool


class DepartmentRef(ORM):
    id: int
    name: str


class UserOut(ORM):
    id: int
    name: str
    email: str
    role: str
    department: DepartmentRef | None = None
    is_active: bool
    last_login_at: UTC | None = None
    created_at: UTC


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class SessionOut(ORM):
    id: int
    user_id: int
    ip_address: str | None
    user_agent: str | None
    created_at: UTC
    last_used_at: UTC
    expires_at: UTC
    current: bool = False


class LoginHistoryOut(ORM):
    id: int
    user_id: int | None
    email: str
    portal: str
    success: bool
    reason: str | None
    ip_address: str | None
    user_agent: str | None
    created_at: UTC
    logout_at: UTC | None
    user_name: str | None = None
    role: str | None = None


class DepartmentIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None


class DepartmentOut(ORM):
    id: int
    name: str
    description: str | None
    users: int = 0
    created_at: UTC


# ── documents & workflow ─────────────────────────────────────────────────────
class DocumentOut(ORM):
    id: int
    user_id: int
    owner_name: str | None
    filename: str
    file_size: int
    file_ext: str
    document_type: str | None
    sub_type: str | None
    status: str
    confidence: float | None
    reference: str | None
    risk_score: int
    decision_reasons: list[str]
    routed_to: str | None
    assigned_reviewer_id: int | None
    required_role: str | None = None
    can_retry: bool = False
    attempts: int = 0         # approval level an escalated document needs (approval rules)
    current_stage: str | None = None
    version_id: int
    created_at: UTC
    updated_at: UTC
    deleted_at: UTC | None = None


class RiskFlag(BaseModel):
    flag: str
    points: int


class DocumentDetailOut(DocumentOut):
    fields: dict[str, Any] | None
    extraction_method: str | None
    sha256: str
    text_preview: str | None = None
    scores: dict[str, float] | None = None
    entities: dict[str, list[str]] | None = None
    risk_flags: list[RiskFlag] = []
    field_completeness: float | None = None


class AgentLogOut(ORM):
    id: int
    agent_name: str
    action: str
    output: dict[str, Any] | None
    success: bool
    duration_ms: int
    timestamp: UTC


class WorkflowRunOut(ORM):
    id: int
    current_stage: str
    confidence: float | None
    decision: str | None
    error: str | None
    started_at: UTC
    finished_at: UTC | None
    logs: list[AgentLogOut] = []


class ApprovalOut(ORM):
    id: int
    reviewer_id: int
    reviewer_name: str | None
    decision: str
    comments: str | None
    created_at: UTC


class WorkflowOut(BaseModel):
    document: DocumentOut
    runs: list[WorkflowRunOut]
    approvals: list[ApprovalOut]


class ReviewIn(BaseModel):
    comments: ShortText | None = None
    version_id: int | None = Field(None, description="Version the reviewer saw; a mismatch returns 409")
    document_type: Literal["invoice", "contract", "email", "leave", "report"] | None = Field(
        None, description="The correct type, if the classifier got it wrong (queued as a training example)")


class BulkIdsIn(BaseModel):
    ids: Annotated[list[int], Field(min_length=1, max_length=200)]


# ── notifications / chat / audit ─────────────────────────────────────────────
class NotificationOut(ORM):
    id: int
    document_id: int | None
    message: str
    level: str
    is_read: bool
    created_at: UTC


class ChatIn(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    lang: Literal["en", "ta"] = "en"         # the language the answer is shown in (questions may be in either)


class ChatCard(BaseModel):
    id: int
    reference: str
    document_type: str | None
    status: str


class ChatOut(BaseModel):
    reply: str
    cards: list[ChatCard] = []
    suggestions: list[str] = []
    engine: Literal["rules", "llm"] = "rules"
    duplicate: bool = False          # the same message was just sent: the earlier reply is returned, not stored again


class ChatHistoryOut(ORM):
    id: int
    message: str
    response: str
    engine: str = "rules"
    created_at: UTC


class AssistantStatusOut(BaseModel):
    mode: Literal["rules", "llm"]
    provider: str
    model: str | None
    available: bool
    detail: str
    search: str = "keyword"


class AuditOut(ORM):
    id: int
    user_id: int | None
    user_name: str | None = None
    action: str
    entity_type: str | None
    entity_id: int | None
    details: str | None
    ip_address: str | None
    user_agent: str | None
    request_id: str | None
    timestamp: UTC


# ── learning from reviewers ──────────────────────────────────────────────────
class TrainingExampleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())
    id: int
    document_id: int
    document_reference: str | None
    document_filename: str | None
    kind: str
    predicted_type: str | None
    label: str
    model_confidence: float | None
    status: str
    proposed_by_id: int | None
    proposed_by_name: str | None
    proposed_at: UTC
    decided_by_name: str | None
    decided_at: UTC | None
    self_accepted: bool
    used_in_version_id: int | None
    has_text: bool
    text_preview: str | None


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())
    id: int
    tag: str
    status: str
    parent_id: int | None
    created_by_name: str | None
    created_at: UTC
    finished_at: UTC | None
    activated_at: UTC | None
    activated_by_name: str | None
    gate_passed: bool | None
    report: dict | None
    error: str | None
    is_live: bool


class ModelStatusOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    live: ModelVersionOut
    mode: str
    queue: dict
    training: ModelVersionOut | None
    two_person_rule: bool
    retention_days: int


class AcceptManyOut(BaseModel):
    accepted: list[int]
    skipped: list[dict]
