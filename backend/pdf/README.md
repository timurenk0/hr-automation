# PDF document identifiers

`identifier` is a required display label returned by `POST /api/upload-pdf`,
`GET /api/pdf`, and `GET /api/pdf/{document_id}`. The original upload name remains
in `filename`. Documents are still addressed by their UUID; labels can repeat.
The identifier is a display label, not a verified person's name or identity. A
prominent heading can be a document title, organization, or other text.

Upload and detail responses include `identifier` alongside `id`, `filename`,
`content`, `created_at`, and `links`. List items include the same metadata and
links, omitting `content`. For example, these fields can differ:

```json
{
  "identifier": "Application — Research Engineer",
  "filename": "uploaded-cv-2026.pdf"
}
```

The parser uses `pypdf`'s `visitor_text` while extracting the first page's content.
Each page is extracted once. The collector inspects the top 25% of the visible
crop box and combines the text and user transformation matrices to obtain page
coordinates and effective font sizes. Subsequent pages cannot supply a heading.
Text and link extraction retain their existing behavior.

Starting selection rules:

- Keep only the first of identical text fragments drawn at nearly the same
  origin and font size, before reconstructing heading lines. Position and size
  differences must each be within the smaller of one point or 5% of the smaller
  font size. This handles overlapping bold/shadow copies without removing
  repeated words at distinct positions or changing the extracted document text.
- Group fragments with baselines within 2 points or 15% of the smaller font size.
  Sort each line's fragments left to right. Preserve supplied spaces and estimate
  missing spaces using half-em glyph widths. Large horizontal gaps (over three
  font sizes) separate candidate lines rather than joining unrelated columns.
- Normalize Unicode to NFC, remove byte-order marks and zero-width spaces, and
  collapse whitespace. Preserve Unicode letters and punctuation.
- Accept lines up to 120 characters and 12 words, containing at least one letter.
  Reject email addresses and URL-like text, as well as numeric/symbol-only lines.
- Use the smallest fragment font on a line, so a large drop cap does not make
  small text appear prominent. Select the largest eligible line only if its font
  is at least 25% larger than every competing eligible line and the median body
  font size. Repeated identical headings count as one candidate.
- If there is no comparison text, require a heading of at least 16 points.

The fallback is the normalized filename. It is used for blank/scanned PDFs,
missing or invalid header font/geometry information, rotated pages, ambiguous
headings, and headers whose positions cannot be recovered reliably. A visitor
fragment containing multiple nonempty lines has insufficient per-line geometry
and also falls back. These are conservative layout heuristics; complex PDFs and
proportional fonts can still make line reconstruction approximate. No OCR or NLP
dependency is introduced. Standalone byte-stream parser calls without a supplied
filename use `Document` as their last fallback; HTTP uploads always supply and
validate the original filename.

The service saves the selected label with content and links in the existing
transaction. List queries explicitly load `identifier` without loading content;
GET requests serialize stored values without parsing PDFs again.
The duplicate-fragment correction applies to newly parsed uploads. Existing
persisted identifiers are not rewritten automatically.

## Migration and rollout

From `backend/`, apply and verify migrations before running the updated code:

```bash
.venv/bin/alembic upgrade head
.venv/bin/alembic current
.venv/bin/alembic check
```

For the Compose deployment, build the updated backend image and run migrations
before starting the application against the existing database:

```bash
docker compose build backend
docker compose run --rm --no-deps backend alembic upgrade head
docker compose up -d backend
```

These commands assume the configured PostgreSQL service is already running.
Startup does not apply migrations. The expected head is `0006_pdf_identifier`.

Revision `0006_pdf_identifier` follows the unchanged `0005_pdf_full_name` and
renames `full_name` to `identifier`. Nonblank stored values are preserved exactly.
NULL or Unicode-whitespace-only values are filled from nonblank filenames,
preserving those filenames exactly. Legacy rows with blank filenames receive
`Document <document UUID>`. The column is then made non-nullable with no server
default. Original filenames, content, IDs, timestamps, and links are retained.

Downgrade renames the column back and makes it nullable. Backfilled labels remain
as values in `full_name`; original NULL values cannot be reconstructed.
Historical revisions are tested using their reflected schema rather than today's
ORM mapping. Application startup does not run migrations.

## Verification

```bash
python -m pytest tests/test_pdf_identifier.py tests/test_pdf_service.py tests/test_pdf_repository.py -q
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost/test-db' \
  python -m pytest tests/test_pdf_identifier_migrations.py tests/test_pdf_full_name_migrations.py tests/test_pdf_migrations.py tests/test_pdf_router.py -q
```

The PostgreSQL command requires a dedicated test database and permission to create
temporary schemas. Without `PDF_TEST_DATABASE_URL`, those integration tests skip.
For the complete regression and type checks, run:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost/test-db' \
  .venv/bin/python -m pytest tests -q
.venv/bin/pyright --pythonpath .venv/bin/python .
```

From the repository root, verify a fresh production image with:

```bash
docker build --no-cache --target runtime -t hr-backend:identifier ./backend
```

Tests use positioned Unicode PDFs and cover fragment ordering, typography,
ambiguity, missing fonts, blank/image-only documents, transformations/crop boxes,
filename fallback, migration preservation/backfill, and upload → storage → list →
detail consistency. No frontend changes are part of this feature.
