"""Add durable agent run state and lease heartbeat."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_agent_runs"
down_revision = "0007_conv_msg_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        sa.Column("run_id", sa.String(length=200), nullable=False),
        sa.Column("thread_id", sa.String(length=64), nullable=False),
        sa.Column("source_message_id", sa.String(length=36), nullable=True),
        sa.Column("owner_id", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("checkpoint_thread_id", sa.String(length=300), nullable=False),
        sa.Column("agent_id", sa.String(length=160), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(length=100), nullable=True),
        sa.Column("failure_detail", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("run_id"),
    )
    for name, column in (
        ("thread_id", "thread_id"),
        ("source_message_id", "source_message_id"),
        ("owner_id", "owner_id"),
        ("status", "status"),
        ("started_at", "started_at"),
    ):
        op.create_index(f"ix_agent_runs_{name}", "agent_runs", [column])


def downgrade() -> None:
    op.drop_table("agent_runs")
