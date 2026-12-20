"""Approval rules and approver roles: manager / senior_admin roles, documents.required_role, and the
amount-tier, partner, department and document-type rule tables. Existing rows are kept as they are.

Revision ID: 0005_approval_rules
Revises: 0004_model_learning
Create Date: 2026-11-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_approval_rules"
down_revision = "0004_model_learning"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
LEVELS = ("manager", "admin", "senior_admin")


def _in(column, values):
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _role_ok(column, nullable=True):
    rule = _in(column, LEVELS)
    return f"{column} IS NULL OR {rule}" if nullable else rule


def _timestamps():
    return [sa.Column("created_at", TS, nullable=False), sa.Column("updated_at", TS, nullable=False)]


def _sqlite_guard():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and bind.exec_driver_sql("PRAGMA foreign_keys").scalar():
        raise RuntimeError("Foreign keys are on: re-creating users/documents would cascade-delete their rows. "
                           "Run migrations through migrations/env.py (python -m app.cli migrate).")


def _sqlite_check():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        broken = bind.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise RuntimeError(f"Foreign key check failed after migration 0005: {broken[:5]}")


def upgrade():
    _sqlite_guard()
    # batch mode: SQLite cannot change a CHECK constraint in place; named constraints are carried over
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f("ck_users_role_valid"), type_="check")
        batch.create_check_constraint(op.f("ck_users_role_valid"),
                                      _in("role", ("admin", "employee", "manager", "senior_admin")))
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("required_role", sa.String(20), nullable=True))
        batch.create_check_constraint(op.f("ck_documents_required_role_valid"), _role_ok("required_role"))

    op.create_table(
        "approval_amount_tiers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("min_amount", sa.Float(), nullable=False),
        sa.Column("max_amount", sa.Float(), nullable=True),
        sa.Column("auto_approve", sa.Boolean(), nullable=False),
        sa.Column("required_role", sa.String(20), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("min_amount >= 0", name=op.f("ck_approval_amount_tiers_min_positive")),
        sa.CheckConstraint("max_amount IS NULL OR max_amount > min_amount",
                           name=op.f("ck_approval_amount_tiers_max_above_min")),
        sa.CheckConstraint(_role_ok("required_role"), name=op.f("ck_approval_amount_tiers_role_valid")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_amount_tiers")),
    )
    op.create_index(op.f("ix_approval_amount_tiers_created_at"), "approval_amount_tiers", ["created_at"])

    op.create_table(
        "partner_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("partner_code", sa.String(40), nullable=False),
        sa.Column("max_auto_amount", sa.Float(), nullable=True),
        sa.Column("required_role", sa.String(20), nullable=False),
        sa.Column("doc_types", JSON, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("max_auto_amount IS NULL OR max_auto_amount >= 0",
                           name=op.f("ck_partner_rules_max_positive")),
        sa.CheckConstraint(_role_ok("required_role", nullable=False), name=op.f("ck_partner_rules_role_valid")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_rules")),
        sa.UniqueConstraint("partner_code", name=op.f("uq_partner_rules_partner_code")),
    )
    op.create_index(op.f("ix_partner_rules_created_at"), "partner_rules", ["created_at"])

    op.create_table(
        "department_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("max_auto_amount", sa.Float(), nullable=True),
        sa.Column("required_role", sa.String(20), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("max_auto_amount IS NULL OR max_auto_amount >= 0",
                           name=op.f("ck_department_rules_max_positive")),
        sa.CheckConstraint(_role_ok("required_role", nullable=False), name=op.f("ck_department_rules_role_valid")),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="CASCADE",
                                name=op.f("fk_department_rules_department_id_departments")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_department_rules")),
        sa.UniqueConstraint("department_id", name=op.f("uq_department_rules_department_id")),
    )
    op.create_index(op.f("ix_department_rules_created_at"), "department_rules", ["created_at"])

    op.create_table(
        "doctype_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("doc_type", sa.String(20), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("use_amount_tiers", sa.Boolean(), nullable=False),
        sa.Column("required_role", sa.String(20), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(_in("doc_type", ("invoice", "contract", "report", "leave", "email")),
                           name=op.f("ck_doctype_rules_type_valid")),
        sa.CheckConstraint(_in("mode", ("rules", "always_review")), name=op.f("ck_doctype_rules_mode_valid")),
        sa.CheckConstraint(_role_ok("required_role"), name=op.f("ck_doctype_rules_role_valid")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_doctype_rules")),
        sa.UniqueConstraint("doc_type", name=op.f("uq_doctype_rules_doc_type")),
    )
    op.create_index(op.f("ix_doctype_rules_created_at"), "doctype_rules", ["created_at"])
    _sqlite_check()


def downgrade():
    for table in ("doctype_rules", "department_rules", "partner_rules", "approval_amount_tiers"):
        op.drop_index(op.f(f"ix_{table}_created_at"), table_name=table)
        op.drop_table(table)
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint(op.f("ck_documents_required_role_valid"), type_="check")
        batch.drop_column("required_role")
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f("ck_users_role_valid"), type_="check")
        batch.create_check_constraint(op.f("ck_users_role_valid"), _in("role", ("admin", "employee")))
