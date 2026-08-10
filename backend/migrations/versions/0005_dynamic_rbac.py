"""Create database-backed roles and permissions."""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0005_dynamic_rbac"
down_revision = "0004_python_tools"
branch_labels = None
depends_on = None

ALL_PERMISSIONS = [
    "platform:read",
    "agents:read",
    "agents:write",
    "agents:delete",
    "mcp:read",
    "mcp:write",
    "models:read",
    "models:write",
    "tools:read",
    "tools:write",
    "a2a:read",
    "a2a:write",
    "config:reload",
    "audit:read",
    "users:read",
    "users:write",
    "roles:read",
    "roles:write",
    "playground:use",
    "metrics:read",
]

VIEWER_PERMISSIONS = [
    "platform:read",
    "agents:read",
    "mcp:read",
    "models:read",
    "tools:read",
    "a2a:read",
    "playground:use",
]

EDITOR_PERMISSIONS = [
    "platform:read",
    "agents:read",
    "agents:write",
    "mcp:read",
    "mcp:write",
    "models:read",
    "models:write",
    "tools:read",
    "tools:write",
    "a2a:read",
    "a2a:write",
    "config:reload",
    "playground:use",
]


def upgrade() -> None:
    op.create_table(
        "platform_roles",
        sa.Column("slug", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("permissions", sa.JSON(), nullable=False),
        sa.Column("is_system", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("slug"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_platform_roles_is_system", "platform_roles", ["is_system"])
    table = sa.table(
        "platform_roles",
        sa.column("slug", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("permissions", sa.JSON),
        sa.column("is_system", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(UTC)
    op.bulk_insert(
        table,
        [
            {
                "slug": "viewer",
                "name": "Viewer",
                "description": "Read-only platform access.",
                "permissions": VIEWER_PERMISSIONS,
                "is_system": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "slug": "editor",
                "name": "Editor",
                "description": "Build and operate agents without identity administration.",
                "permissions": EDITOR_PERMISSIONS,
                "is_system": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "slug": "admin",
                "name": "Administrator",
                "description": "Unrestricted platform administration.",
                "permissions": ALL_PERMISSIONS,
                "is_system": True,
                "created_at": now,
                "updated_at": now,
            },
        ],
    )
    op.alter_column(
        "platform_users",
        "role",
        existing_type=sa.String(length=30),
        type_=sa.String(length=50),
        existing_nullable=False,
    )
    op.create_foreign_key(
        "fk_platform_users_role",
        "platform_users",
        "platform_roles",
        ["role"],
        ["slug"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_platform_users_role", "platform_users", type_="foreignkey")
    op.alter_column(
        "platform_users",
        "role",
        existing_type=sa.String(length=50),
        type_=sa.String(length=30),
        existing_nullable=False,
    )
    op.drop_table("platform_roles")
