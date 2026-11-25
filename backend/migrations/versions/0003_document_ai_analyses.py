"""Persist CV analyses independently of PDF documents and scraping results."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0003_document_ai_analyses"
down_revision = "0002_scrape_results"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_ai_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("result", postgresql.JSONB(none_as_null=True), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=255), nullable=False),
        sa.Column("prompt_version", sa.String(length=50), nullable=False),
        sa.Column("schema_version", sa.String(length=50), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["document_id"], ["pdf_documents.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_document_ai_analyses_latest", "document_ai_analyses", ["document_id", "created_at", "id"],
    )
    op.create_index(
        "ix_document_ai_analyses_cache", "document_ai_analyses",
        ["document_id", "source_hash", "model_name", "prompt_version", "schema_version", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_document_ai_analyses_cache", table_name="document_ai_analyses")
    op.drop_index("ix_document_ai_analyses_latest", table_name="document_ai_analyses")
    op.drop_table("document_ai_analyses")
