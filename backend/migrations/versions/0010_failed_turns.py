"""Persist failed queue turns for recovery actions."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_failed_turns"
down_revision = "0009_agent_interrupts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "failed_turns",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("thread_id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=200), nullable=True),
        sa.Column("turn_data", sa.JSON(), nullable=False),
        sa.Column("failure_code", sa.String(length=100), nullable=True),
        sa.Column("failure_detail", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("thread_id", name="uq_failed_turn_thread"),
    )
    op.create_index("ix_failed_turns_thread_id", "failed_turns", ["thread_id"])
    op.create_index("ix_failed_turns_run_id", "failed_turns", ["run_id"])
    op.create_index("ix_failed_turns_created_at", "failed_turns", ["created_at"])
    op.create_index("ix_failed_turns_updated_at", "failed_turns", ["updated_at"])


def downgrade() -> None:
    op.drop_table("failed_turns")
