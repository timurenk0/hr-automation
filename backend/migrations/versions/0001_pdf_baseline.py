"""Baseline for the existing PDF documents and extracted links."""

from alembic import op
import sqlalchemy as sa


revision = "0001_pdf_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pdf_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "pdf_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=50), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"], ["pdf_documents.id"], ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id", "platform", "url", name="uq_pdf_links_source",
        ),
    )
    op.create_index("ix_pdf_links_document_id", "pdf_links", ["document_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_pdf_links_document_id", table_name="pdf_links")
    op.drop_table("pdf_links")
    op.drop_table("pdf_documents")
