"""Create identity, refresh-session and audit tables."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_security_identity_audit"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("username"),
    )
    op.create_index("ix_platform_users_username", "platform_users", ["username"])
    op.create_index("ix_platform_users_role", "platform_users", ["role"])
    op.create_index("ix_platform_users_is_active", "platform_users", ["is_active"])
    op.create_index("ix_platform_users_created_at", "platform_users", ["created_at"])

    op.create_table(
        "platform_auth_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["platform_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("refresh_token_hash"),
    )
    op.create_index("ix_platform_auth_sessions_user_id", "platform_auth_sessions", ["user_id"])
    op.create_index(
        "ix_platform_auth_sessions_expires_at",
        "platform_auth_sessions",
        ["expires_at"],
    )

    op.create_table(
        "platform_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), nullable=True),
        sa.Column("actor_username", sa.String(length=100), nullable=False),
        sa.Column("actor_role", sa.String(length=30), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=100), nullable=False),
        sa.Column("resource_id", sa.String(length=300), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("before_data", sa.JSON(), nullable=True),
        sa.Column("after_data", sa.JSON(), nullable=True),
        sa.Column("metadata_data", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_platform_audit_logs_actor_username",
        "platform_audit_logs",
        ["actor_username"],
    )
    op.create_index("ix_platform_audit_logs_action", "platform_audit_logs", ["action"])
    op.create_index(
        "ix_platform_audit_logs_resource_type",
        "platform_audit_logs",
        ["resource_type"],
    )
    op.create_index("ix_platform_audit_logs_resource_id", "platform_audit_logs", ["resource_id"])
    op.create_index("ix_platform_audit_logs_outcome", "platform_audit_logs", ["outcome"])
    op.create_index("ix_platform_audit_logs_request_id", "platform_audit_logs", ["request_id"])
    op.create_index("ix_platform_audit_logs_created_at", "platform_audit_logs", ["created_at"])
    op.create_index(
        "ix_platform_audit_resource",
        "platform_audit_logs",
        ["resource_type", "resource_id"],
    )
    op.create_index(
        "ix_platform_audit_actor_created",
        "platform_audit_logs",
        ["actor_username", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("platform_audit_logs")
    op.drop_table("platform_auth_sessions")
    op.drop_table("platform_users")
