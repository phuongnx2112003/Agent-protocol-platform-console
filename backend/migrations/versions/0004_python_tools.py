"""Add isolated Python managed tools."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_python_tools"
down_revision = "0003_managed_tools"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "managed_tools",
        sa.Column("tool_type", sa.String(length=20), nullable=False, server_default="http_json"),
    )
    op.add_column("managed_tools", sa.Column("code", sa.Text(), nullable=True))
    op.alter_column("managed_tools", "url", existing_type=sa.String(length=1000), nullable=True)
    op.create_index("ix_managed_tools_tool_type", "managed_tools", ["tool_type"])
    op.alter_column("managed_tools", "tool_type", server_default=None)


def downgrade() -> None:
    op.execute("UPDATE managed_tools SET url = 'https://example.invalid' WHERE url IS NULL")
    op.alter_column("managed_tools", "url", existing_type=sa.String(length=1000), nullable=False)
    op.drop_index("ix_managed_tools_tool_type", table_name="managed_tools")
    op.drop_column("managed_tools", "code")
    op.drop_column("managed_tools", "tool_type")
