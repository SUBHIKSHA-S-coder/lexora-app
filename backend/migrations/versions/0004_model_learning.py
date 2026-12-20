"""Learning from reviewers: training_examples queue and model_versions

Revision ID: 0004_model_learning
Revises: 0003_document_embeddings
Create Date: 2026-11-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_model_learning"
down_revision = "0003_document_embeddings"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _in(column, values):
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade():
    op.create_table(
        "model_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tag", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("activated_at", TS, nullable=True),
        sa.Column("activated_by_id", sa.Integer(), nullable=True),
        sa.Column("gate_passed", sa.Boolean(), nullable=True),
        sa.Column("report", JSON, nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint(_in("status", ("training", "candidate", "failed", "error", "active", "retired")),
                           name=op.f("ck_model_versions_status_valid")),
        sa.ForeignKeyConstraint(["parent_id"], ["model_versions.id"], ondelete="SET NULL",
                                name=op.f("fk_model_versions_parent_id_model_versions")),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_model_versions_created_by_id_users")),
        sa.ForeignKeyConstraint(["activated_by_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_model_versions_activated_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_versions")),
        sa.UniqueConstraint("tag", name=op.f("uq_model_versions_tag")),
    )
    op.create_index(op.f("ix_model_versions_status"), "model_versions", ["status"])
    op.create_index(op.f("ix_model_versions_created_at"), "model_versions", ["created_at"])

    op.create_table(
        "training_examples",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("predicted_type", sa.String(20), nullable=True),
        sa.Column("label", sa.String(20), nullable=False),
        sa.Column("model_confidence", sa.Float(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("proposed_by_id", sa.Integer(), nullable=True),
        sa.Column("proposed_at", TS, nullable=False),
        sa.Column("decided_by_id", sa.Integer(), nullable=True),
        sa.Column("decided_at", TS, nullable=True),
        sa.Column("self_accepted", sa.Boolean(), nullable=False),
        sa.Column("used_in_version_id", sa.Integer(), nullable=True),
        sa.Column("text_purged_at", TS, nullable=True),
        sa.CheckConstraint(_in("kind", ("correction", "confirmation")), name=op.f("ck_training_examples_kind_valid")),
        sa.CheckConstraint(_in("status", ("pending", "accepted", "rejected")),
                           name=op.f("ck_training_examples_status_valid")),
        sa.CheckConstraint(_in("label", ("invoice", "contract", "email", "leave", "report")),
                           name=op.f("ck_training_examples_label_valid")),
        sa.CheckConstraint("model_confidence IS NULL OR (model_confidence >= 0 AND model_confidence <= 1)",
                           name=op.f("ck_training_examples_confidence_range")),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE",
                                name=op.f("fk_training_examples_document_id_documents")),
        sa.ForeignKeyConstraint(["proposed_by_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_training_examples_proposed_by_id_users")),
        sa.ForeignKeyConstraint(["decided_by_id"], ["users.id"], ondelete="SET NULL",
                                name=op.f("fk_training_examples_decided_by_id_users")),
        sa.ForeignKeyConstraint(["used_in_version_id"], ["model_versions.id"], ondelete="SET NULL",
                                name=op.f("fk_training_examples_used_in_version_id_model_versions")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_training_examples")),
        sa.UniqueConstraint("document_id", name=op.f("uq_training_examples_document_id")),
    )
    op.create_index(op.f("ix_training_examples_status"), "training_examples", ["status"])
    op.create_index(op.f("ix_training_examples_proposed_at"), "training_examples", ["proposed_at"])


def downgrade():
    op.drop_index(op.f("ix_training_examples_proposed_at"), table_name="training_examples")
    op.drop_index(op.f("ix_training_examples_status"), table_name="training_examples")
    op.drop_table("training_examples")
    op.drop_index(op.f("ix_model_versions_created_at"), table_name="model_versions")
    op.drop_index(op.f("ix_model_versions_status"), table_name="model_versions")
    op.drop_table("model_versions")
