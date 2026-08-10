"""Add durable message acceptance and dispatch outbox records."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_conv_msg_outbox"
down_revision = "0006_conversation_threads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("thread_id", sa.String(length=64), nullable=False),
        sa.Column("client_message_id", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("mode_requested", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("acceptance_action", sa.String(length=80), nullable=True),
        sa.Column("run_id", sa.String(length=200), nullable=True),
        sa.Column("command_id", sa.String(length=200), nullable=True),
        sa.Column("response_data", sa.JSON(), nullable=True),
        sa.Column("failure_detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "thread_id", "client_message_id", name="uq_conversation_message_client_id"
        ),
    )
    op.create_index("ix_conversation_messages_thread_id", "conversation_messages", ["thread_id"])
    op.create_index("ix_conversation_messages_status", "conversation_messages", ["status"])
    op.create_index("ix_conversation_messages_created_at", "conversation_messages", ["created_at"])
    op.create_index("ix_conversation_messages_updated_at", "conversation_messages", ["updated_at"])

    op.create_table(
        "conversation_outbox",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("message_id", sa.String(length=36), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id"),
    )
    op.create_index("ix_conversation_outbox_message_id", "conversation_outbox", ["message_id"])
    op.create_index("ix_conversation_outbox_status", "conversation_outbox", ["status"])
    op.create_index("ix_conversation_outbox_available_at", "conversation_outbox", ["available_at"])


def downgrade() -> None:
    op.drop_table("conversation_outbox")
    op.drop_table("conversation_messages")
