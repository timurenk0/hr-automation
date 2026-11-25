"""Rename full_name to a required display identifier and backfill legacy rows."""

from alembic import op
import sqlalchemy as sa


revision = "0006_pdf_identifier"
down_revision = "0005_pdf_full_name"
branch_labels = None
depends_on = None

# Match Python's Unicode whitespace normalization when checking blank legacy
# values. Preserve nonblank values and original filenames exactly as stored.
_WHITESPACE = " \t\n\r\v\f\x1c\x1d\x1e\x1f\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"


def upgrade() -> None:
    op.alter_column("pdf_documents", "full_name", new_column_name="identifier", existing_type=sa.Text())
    documents = sa.table(
        "pdf_documents", sa.column("id", sa.Uuid()),
        sa.column("filename", sa.Text()), sa.column("identifier", sa.Text()),
    )
    missing = sa.func.nullif(sa.func.btrim(documents.c.identifier, _WHITESPACE), "").is_(None)
    has_filename = sa.func.nullif(sa.func.btrim(documents.c.filename, _WHITESPACE), "").is_not(None)
    op.execute(documents.update().where(missing).values(identifier=sa.case(
        (has_filename, documents.c.filename),
        else_=sa.literal("Document ") + sa.cast(documents.c.id, sa.Text()),
    )))
    op.alter_column("pdf_documents", "identifier", existing_type=sa.Text(), nullable=False)


def downgrade() -> None:
    # Keep identifiers and backfilled values; the old nullable column can hold
    # them without discarding data. Original NULLs cannot be reconstructed.
    op.alter_column("pdf_documents", "identifier", existing_type=sa.Text(), nullable=True)
    op.alter_column("pdf_documents", "identifier", new_column_name="full_name", existing_type=sa.Text())
