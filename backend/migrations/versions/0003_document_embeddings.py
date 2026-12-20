"""Document embeddings for the assistant's semantic search

Revision ID: 0003_document_embeddings
Revises: 0002_chat_engine
Create Date: 2026-11-22
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_document_embeddings"
down_revision = "0002_chat_engine"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "document_embeddings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("dims", sa.Integer(), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("dims > 0", name=op.f("ck_document_embeddings_dims_positive")),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE",
                                name=op.f("fk_document_embeddings_document_id_documents")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_embeddings")),
        sa.UniqueConstraint("document_id", "model", name="uq_document_embeddings_model"),
    )
    op.create_index(op.f("ix_document_embeddings_document_id"), "document_embeddings", ["document_id"])


def downgrade():
    op.drop_index(op.f("ix_document_embeddings_document_id"), table_name="document_embeddings")
    op.drop_table("document_embeddings")
