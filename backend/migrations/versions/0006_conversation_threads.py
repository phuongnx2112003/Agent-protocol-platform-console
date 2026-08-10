"""Add durable conversation thread ownership metadata."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_conversation_threads"
down_revision = "0005_dynamic_rbac"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_threads",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("owner_user_id", sa.String(length=128), nullable=False),
        sa.Column("tenant_id", sa.String(length=128), nullable=True),
        sa.Column("agent_id", sa.String(length=160), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_conversation_threads_owner_user_id", "conversation_threads", ["owner_user_id"]
    )
    op.create_index("ix_conversation_threads_tenant_id", "conversation_threads", ["tenant_id"])
    op.create_index("ix_conversation_threads_status", "conversation_threads", ["status"])
    op.create_index("ix_conversation_threads_created_at", "conversation_threads", ["created_at"])
    op.create_index("ix_conversation_threads_updated_at", "conversation_threads", ["updated_at"])


def downgrade() -> None:
    op.drop_table("conversation_threads")
