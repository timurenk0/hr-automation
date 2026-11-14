"""Add optional candidate full names without changing existing PDF data."""

from alembic import op
import sqlalchemy as sa


revision = "0005_pdf_full_name"
down_revision = "0004_document_evaluations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pdf_documents", sa.Column("full_name", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("pdf_documents", "full_name")
