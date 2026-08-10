"""Add durable human-input interrupt records."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_agent_interrupts"
down_revision = "0008_agent_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_interrupts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("thread_id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=200), nullable=False),
        sa.Column("checkpoint_id", sa.String(length=300), nullable=True),
        sa.Column("surface_id", sa.String(length=200), nullable=True),
        sa.Column("action_schema", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.String(length=128), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    for name, column in (
        ("thread_id", "thread_id"),
        ("run_id", "run_id"),
        ("status", "status"),
        ("created_at", "created_at"),
    ):
        op.create_index(f"ix_agent_interrupts_{name}", "agent_interrupts", [column])


def downgrade() -> None:
    op.drop_table("agent_interrupts")
