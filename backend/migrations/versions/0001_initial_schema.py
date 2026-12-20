"""Initial Lexora schema (14 tables)

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-20
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TS = sa.DateTime(timezone=True)


def _ts(name, nullable=False, index=False):
    return sa.Column(name, TS, nullable=nullable, index=index)


def upgrade():
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(255), nullable=True),
        _ts("created_at"), _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_departments")),
        sa.UniqueConstraint("name", name=op.f("uq_departments_name")),
    )
    op.create_index(op.f("ix_departments_created_at"), "departments", ["created_at"])

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(180), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        _ts("password_changed_at", True), _ts("last_login_at", True),
        _ts("created_at"), _ts("updated_at"),
        sa.CheckConstraint("role IN ('admin', 'employee')", name=op.f("ck_users_role_valid")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="SET NULL",
                                name=op.f("fk_users_department_id_departments")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_index(op.f("ix_users_role"), "users", ["role"])
    op.create_index(op.f("ix_users_department_id"), "users", ["department_id"])
    op.create_index(op.f("ix_users_created_at"), "users", ["created_at"])

    op.create_table(
        "login_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("email", sa.String(180), nullable=False),
        sa.Column("portal", sa.String(20), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(40), nullable=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        _ts("created_at"), _ts("logout_at", True),
        sa.CheckConstraint("portal IN ('admin', 'employee')", name=op.f("ck_login_history_portal_valid")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_login_history_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_history")),
    )
    op.create_index(op.f("ix_login_history_email"), "login_history", ["email"])
    op.create_index(op.f("ix_login_history_success"), "login_history", ["success"])
    op.create_index(op.f("ix_login_history_created_at"), "login_history", ["created_at"])
    op.create_index("ix_login_history_user_created", "login_history", ["user_id", "created_at"])

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("login_id", sa.Integer(), nullable=True),
        sa.Column("refresh_token_hash", sa.String(64), nullable=False),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        _ts("created_at"), _ts("last_used_at"), _ts("expires_at"), _ts("revoked_at", True),
        sa.Column("revoked_reason", sa.String(40), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name=op.f("fk_user_sessions_user_id_users")),
        sa.ForeignKeyConstraint(["login_id"], ["login_history.id"], ondelete="SET NULL",
                                name=op.f("fk_user_sessions_login_id_login_history")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("refresh_token_hash", name=op.f("uq_user_sessions_refresh_token_hash")),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"])
    op.create_index(op.f("ix_user_sessions_revoked_at"), "user_sessions", ["revoked_at"])

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _ts("expires_at"), _ts("used_at", True),
        sa.Column("requested_ip", sa.String(64), nullable=True),
        _ts("created_at"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name=op.f("fk_password_reset_tokens_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_reset_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_password_reset_tokens_token_hash")),
    )
    op.create_index(op.f("ix_password_reset_tokens_user_id"), "password_reset_tokens", ["user_id"])

    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(80), nullable=False),
        sa.Column("file_ext", sa.String(10), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("document_type", sa.String(20), nullable=True),
        sa.Column("sub_type", sa.String(60), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("reference", sa.String(80), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("extraction_method", sa.String(40), nullable=True),
        sa.Column("fields", JSON, nullable=True),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("routed_to", sa.String(60), nullable=True),
        sa.Column("assigned_reviewer_id", sa.Integer(), nullable=True),
        sa.Column("version_id", sa.Integer(), nullable=False),
        _ts("created_at"), _ts("updated_at"), _ts("deleted_at", True),
        sa.Column("deleted_by_id", sa.Integer(), nullable=True),
        sa.CheckConstraint("status IN ('PENDING', 'UNDER_REVIEW', 'APPROVED', 'REJECTED', 'ESCALATED')",
                           name=op.f("ck_documents_status_valid")),
        sa.CheckConstraint("document_type IS NULL OR document_type IN ('invoice', 'contract', 'email', 'leave', "
                           "'report', 'unknown')", name=op.f("ck_documents_type_valid")),
        sa.CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
                           name=op.f("ck_documents_confidence_range")),
        sa.CheckConstraint("risk_score >= 0 AND risk_score <= 100", name=op.f("ck_documents_risk_range")),
        sa.CheckConstraint("file_size >= 0", name=op.f("ck_documents_size_positive")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_documents_user_id_users")),
        sa.ForeignKeyConstraint(["assigned_reviewer_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_documents_assigned_reviewer_id_users")),
        sa.ForeignKeyConstraint(["deleted_by_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_documents_deleted_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_documents_storage_key")),
    )
    for col in ("user_id", "sha256", "document_type", "status", "reference", "assigned_reviewer_id", "created_at",
                "deleted_at"):
        op.create_index(op.f(f"ix_documents_{col}"), "documents", [col])
    op.create_index("ix_documents_owner_status", "documents", ["user_id", "status"])
    op.create_index("ix_documents_status_updated", "documents", ["status", "updated_at"])

    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("current_stage", sa.String(30), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("decision", sa.String(20), nullable=True),
        sa.Column("class_scores", JSON, nullable=True),
        sa.Column("entities", JSON, nullable=True),
        sa.Column("field_completeness", sa.Float(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        _ts("started_at"), _ts("finished_at", True),
        sa.CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
                           name=op.f("ck_workflow_runs_confidence_range")),
        sa.CheckConstraint("decision IS NULL OR decision IN ('PENDING', 'UNDER_REVIEW', 'APPROVED', 'REJECTED', "
                           "'ESCALATED')", name=op.f("ck_workflow_runs_decision_valid")),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE",
                                name=op.f("fk_workflow_runs_document_id_documents")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_runs")),
    )
    op.create_index(op.f("ix_workflow_runs_document_id"), "workflow_runs", ["document_id"])

    op.create_table(
        "agent_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workflow_id", sa.Integer(), nullable=False),
        sa.Column("agent_name", sa.String(40), nullable=False),
        sa.Column("action", sa.String(255), nullable=False),
        sa.Column("output", JSON, nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        _ts("timestamp"),
        sa.CheckConstraint("duration_ms >= 0", name=op.f("ck_agent_logs_duration_positive")),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflow_runs.id"], ondelete="CASCADE",
                                name=op.f("fk_agent_logs_workflow_id_workflow_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_logs")),
    )
    op.create_index(op.f("ix_agent_logs_workflow_id"), "agent_logs", ["workflow_id"])
    op.create_index(op.f("ix_agent_logs_agent_name"), "agent_logs", ["agent_name"])
    op.create_index(op.f("ix_agent_logs_timestamp"), "agent_logs", ["timestamp"])

    op.create_table(
        "document_findings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.CheckConstraint("kind IN ('reason', 'risk')", name=op.f("ck_document_findings_kind_valid")),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE",
                                name=op.f("fk_document_findings_document_id_documents")),
        sa.ForeignKeyConstraint(["run_id"], ["workflow_runs.id"], ondelete="SET NULL",
                                name=op.f("fk_document_findings_run_id_workflow_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_findings")),
        sa.UniqueConstraint("document_id", "kind", "position", name="uq_document_findings_order"),
    )
    op.create_index(op.f("ix_document_findings_document_id"), "document_findings", ["document_id"])

    op.create_table(
        "approvals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("comments", sa.Text(), nullable=True),
        _ts("created_at"),
        sa.CheckConstraint("decision IN ('APPROVED', 'REJECTED')", name=op.f("ck_approvals_decision_valid")),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE",
                                name=op.f("fk_approvals_document_id_documents")),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_approvals_reviewer_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approvals")),
    )
    op.create_index(op.f("ix_approvals_document_id"), "approvals", ["document_id"])
    op.create_index(op.f("ix_approvals_reviewer_id"), "approvals", ["reviewer_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=True),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False),
        _ts("created_at"),
        sa.CheckConstraint("level IN ('info', 'success', 'warning', 'danger')", name=op.f("ck_notifications_level_valid")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE", name=op.f("fk_notifications_user_id_users")),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE",
                                name=op.f("fk_notifications_document_id_documents")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(op.f("ix_notifications_user_id"), "notifications", ["user_id"])
    op.create_index(op.f("ix_notifications_document_id"), "notifications", ["document_id"])
    op.create_index("ix_notifications_user_unread", "notifications", ["user_id", "is_read"])

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("response", sa.Text(), nullable=False),
        _ts("created_at"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE", name=op.f("fk_chat_messages_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
    )
    op.create_index(op.f("ix_chat_messages_user_id"), "chat_messages", ["user_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column("request_id", sa.String(36), nullable=True),
        _ts("timestamp"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL", name=op.f("fk_audit_logs_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(op.f("ix_audit_logs_user_id"), "audit_logs", ["user_id"])
    op.create_index(op.f("ix_audit_logs_action"), "audit_logs", ["action"])
    op.create_index(op.f("ix_audit_logs_timestamp"), "audit_logs", ["timestamp"])
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"])

    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("value", JSON, nullable=False),
        _ts("updated_at"),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("version_id", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_app_settings_updated_by_id_users")),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_app_settings")),
    )


def downgrade():
    for t in ("app_settings", "audit_logs", "chat_messages", "notifications", "approvals", "document_findings",
              "agent_logs", "workflow_runs", "documents", "password_reset_tokens", "user_sessions", "login_history",
              "users", "departments"):
        op.drop_table(t)
