"""Persist the latest scraping outcome for each saved PDF link."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0002_scrape_results"
down_revision = "0001_pdf_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scrape_results",
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("data", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column(
            "attempted_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("scraped_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("link_id"),
        sa.ForeignKeyConstraint(["link_id"], ["pdf_links.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed', 'skipped')",
            name="ck_scrape_results_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("scrape_results")
