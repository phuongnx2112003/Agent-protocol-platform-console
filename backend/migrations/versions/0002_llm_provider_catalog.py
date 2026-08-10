"""Create managed LLM provider and model catalog."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "0002_llm_provider_catalog"
down_revision = "0001_security_identity_audit"
branch_labels = None
depends_on = None


PROVIDERS = [
    ("openai", "OpenAI", "openai_compatible", "https://api.openai.com/v1"),
    ("anthropic", "Anthropic", "anthropic", "https://api.anthropic.com"),
    ("google-gemini", "Google Gemini", "google_genai", None),
    ("openrouter", "OpenRouter", "openai_compatible", "https://openrouter.ai/api/v1"),
    ("groq", "Groq", "openai_compatible", "https://api.groq.com/openai/v1"),
    ("mistral", "Mistral AI", "openai_compatible", "https://api.mistral.ai/v1"),
    ("deepseek", "DeepSeek", "openai_compatible", "https://api.deepseek.com/v1"),
    ("xai", "xAI", "openai_compatible", "https://api.x.ai/v1"),
    ("together", "Together AI", "openai_compatible", "https://api.together.xyz/v1"),
    ("fireworks", "Fireworks AI", "openai_compatible", "https://api.fireworks.ai/inference/v1"),
    ("ollama", "Ollama", "ollama_native", "http://host.docker.internal:11434"),
]


def upgrade() -> None:
    op.create_table(
        "llm_providers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("provider_type", sa.String(length=40), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=True),
        sa.Column("api_key_ciphertext", sa.Text(), nullable=True),
        sa.Column("api_key_hint", sa.String(length=32), nullable=True),
        sa.Column("headers", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("ix_llm_providers_slug", "llm_providers", ["slug"])
    op.create_index("ix_llm_providers_provider_type", "llm_providers", ["provider_type"])
    op.create_index("ix_llm_providers_enabled", "llm_providers", ["enabled"])

    op.create_table(
        "llm_models",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("provider_id", sa.String(length=36), nullable=False),
        sa.Column("registry_name", sa.String(length=160), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("model_id", sa.String(length=300), nullable=False),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("timeout_seconds", sa.Float(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("enable_thinking", sa.Boolean(), nullable=False),
        sa.Column("extra", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["provider_id"], ["llm_providers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider_id", "model_id", name="uq_llm_model_provider_model"),
        sa.UniqueConstraint("registry_name"),
    )
    op.create_index("ix_llm_models_provider_id", "llm_models", ["provider_id"])
    op.create_index("ix_llm_models_registry_name", "llm_models", ["registry_name"])
    op.create_index("ix_llm_models_enabled", "llm_models", ["enabled"])

    table = sa.table(
        "llm_providers",
        sa.column("id", sa.String),
        sa.column("slug", sa.String),
        sa.column("name", sa.String),
        sa.column("provider_type", sa.String),
        sa.column("base_url", sa.String),
        sa.column("headers", sa.JSON),
        sa.column("enabled", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(UTC)
    op.bulk_insert(
        table,
        [
            {
                "id": str(uuid4()),
                "slug": slug,
                "name": name,
                "provider_type": provider_type,
                "base_url": base_url,
                "headers": {},
                "enabled": False,
                "created_at": now,
                "updated_at": now,
            }
            for slug, name, provider_type, base_url in PROVIDERS
        ],
    )


def downgrade() -> None:
    op.drop_table("llm_models")
    op.drop_table("llm_providers")
