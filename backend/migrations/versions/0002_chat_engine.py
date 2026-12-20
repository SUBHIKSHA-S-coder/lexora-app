"""Record which engine answered each chat message (language model or rule-based fallback)

Revision ID: 0002_chat_engine
Revises: 0001_initial
Create Date: 2026-11-22
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_chat_engine"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    # batch mode: SQLite cannot add a CHECK constraint to an existing table in place
    with op.batch_alter_table("chat_messages") as batch:
        batch.add_column(sa.Column("engine", sa.String(10), nullable=False, server_default="rules"))
        batch.create_check_constraint(op.f("ck_chat_messages_engine_valid"), "engine IN ('rules', 'llm')")


def downgrade():
    with op.batch_alter_table("chat_messages") as batch:
        batch.drop_constraint(op.f("ck_chat_messages_engine_valid"), type_="check")
        batch.drop_column("engine")
