"""Persist job-specific candidate evaluations without changing existing CV analyses."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0004_document_evaluations"
down_revision = "0003_document_ai_analyses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_evaluations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("job_description", sa.Text(), nullable=False),
        sa.Column("job_description_hash", sa.String(64), nullable=False),
        sa.Column("context_hash", sa.String(64), nullable=False),
        sa.Column("candidate_context", postgresql.JSONB(none_as_null=True), nullable=False),
        sa.Column("result", postgresql.JSONB(none_as_null=True), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("prompt_version", sa.String(50), nullable=False),
        sa.Column("schema_version", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["document_id"], ["pdf_documents.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_document_evaluations_latest", "document_evaluations", ["document_id", "created_at", "id"],
    )
    op.create_index(
        "ix_document_evaluations_cache", "document_evaluations", [
            "document_id", "job_description_hash", "context_hash", "model_name",
            "prompt_version", "schema_version", "created_at", "id",
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_document_evaluations_cache", table_name="document_evaluations")
    op.drop_index("ix_document_evaluations_latest", table_name="document_evaluations")
    op.drop_table("document_evaluations")
