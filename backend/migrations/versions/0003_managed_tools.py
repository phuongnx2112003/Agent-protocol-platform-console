"""Create encrypted managed HTTP tool catalog."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_managed_tools"
down_revision = "0002_llm_provider_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "managed_tools",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("headers", sa.JSON(), nullable=False),
        sa.Column("auth_header", sa.String(length=200), nullable=False),
        sa.Column("auth_prefix", sa.String(length=100), nullable=False),
        sa.Column("api_key_ciphertext", sa.Text(), nullable=True),
        sa.Column("api_key_hint", sa.String(length=32), nullable=True),
        sa.Column("input_schema", sa.JSON(), nullable=False),
        sa.Column("response_mode", sa.String(length=20), nullable=False),
        sa.Column("timeout_seconds", sa.Float(), nullable=False),
        sa.Column("allow_private_network", sa.Boolean(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_managed_tools_name", "managed_tools", ["name"])
    op.create_index("ix_managed_tools_enabled", "managed_tools", ["enabled"])


def downgrade() -> None:
    op.drop_table("managed_tools")
