# Database schema migrations

Run all commands below from `backend/`, using the existing virtual environment.
Alembic reads `DATABASE_URL` through `core.config.get_settings()` (environment or
the repository root `.env`). The URL belongs there, never in `alembic.ini` or a
revision file. Install `requirements.txt` for migration commands, or
`requirements-dev.txt` when running the verification tests below. The development
file includes the runtime requirements. No migration runs during application startup.

The baseline revision is `0001_pdf_baseline`. Its explicit table definitions
describe the historical PDF schema without importing the application, parser, or
scraping providers. Alembic loads current model metadata separately for comparisons.
Future model changes require reviewed revisions; `create_all()` is only used by
isolated tests, not as an application migration mechanism.

## Fresh PostgreSQL database

Point `DATABASE_URL` at the intended empty database, then run:

```bash
.venv/bin/alembic upgrade head
.venv/bin/alembic current
.venv/bin/alembic check
```

The first command creates `pdf_documents`, `pdf_links`, `scrape_results`,
`document_ai_analyses`, `document_evaluations`, and `alembic_version`. The second revision,
`0002_scrape_results`, adds scraping outcomes. The third revision,
`0003_document_ai_analyses`, adds CV results and provenance. The fourth revision,
`0004_document_evaluations`, adds job-specific evaluations with JSONB results and
candidate snapshots, input hashes, and model/prompt/schema metadata. It is needed
because CV-analysis persistence cannot represent a job evaluation's different
payload and cache identity. These revisions do not change existing PDF columns
or recreate existing tables. Revision `0005_pdf_full_name` adds nullable
`pdf_documents.full_name TEXT` without a default or backfill. Existing documents
retain their data and have `NULL` names at revision 0005.

Revision `0006_pdf_identifier` then renames `full_name` to required `identifier`,
preserves nonblank stored values, and fills missing/whitespace-only values from
filenames. Legacy rows with blank filenames receive `Document <UUID>`.
It preserves document IDs, original filenames, text, timestamps, and links.
Downgrade to 0005 renames the column back and makes it nullable, preserving the
backfilled strings. Apply upgrades before running the updated PDF application:

```bash
.venv/bin/alembic upgrade head
```

Downgrading from `0005_pdf_full_name` to `0004_document_evaluations` drops only
`full_name`, including any saved names; documents, links, scraping results, and
evaluations remain. Exercise downgrade verification in a disposable database.

Alembic does not create the PostgreSQL database itself. From the repository root,
the equivalent migration command for the existing Compose backend is:

```bash
docker compose exec backend alembic upgrade head
```

The AI revision preserves existing document, link, and scraping rows. It does
not add, remove, or transfer data from a manually created `pdf_documents.ai_analysis`
column. Legacy data requires an explicit future transfer with known provenance.
Downgrading to `0002_scrape_results` removes only the analysis table and its
indexes, including any analysis rows; use a disposable database for downgrade tests.

## Existing tables created before Alembic

Do not run the baseline upgrade against existing PDF tables. Do not drop or
recreate them, and do not stamp merely because both table names exist. Back up
the database using your normal backup procedure before adopting migrations.

First inspect the revision state and generate the exact baseline SQL for review:

```bash
.venv/bin/alembic current
.venv/bin/alembic upgrade 0001_pdf_baseline --sql > /tmp/pdf-baseline.sql
```

The SQL generation command is offline and does not alter the database. If
`current` already reports a revision, investigate that history before stamping.
An unknown revision is not a reason to overwrite migration history.

Inspect the actual target database using the same configured URL. This command
only reads schema metadata and does not print connection credentials:

```bash
.venv/bin/python - <<'PY'
from pprint import pprint
from sqlalchemy import inspect
from core.database import get_engine

inspector = inspect(get_engine())
for table in ("pdf_documents", "pdf_links"):
    print(table)
    pprint(inspector.get_columns(table))
    pprint(inspector.get_pk_constraint(table))
    pprint(inspector.get_foreign_keys(table))
    pprint(inspector.get_unique_constraints(table))
    pprint(inspector.get_indexes(table))
PY
```

Compare the output with `/tmp/pdf-baseline.sql` and the baseline revision. Verify
all of the following, including the primary keys, which Alembic autogeneration
does not reliably compare:

- `pdf_documents`: `id UUID PRIMARY KEY`, `filename TEXT`, `content TEXT`,
  `created_at TIMESTAMP WITH TIME ZONE DEFAULT now()`; every column is NOT NULL.
- `pdf_links`: `id UUID PRIMARY KEY`, `document_id UUID`, `platform VARCHAR(50)`,
  `url TEXT`; every column is NOT NULL.
- Both UUID primary keys use application-side `uuid4` defaults in the ORM, with
  **no database UUID default**. No other column has a server default except
  `created_at`. Do not add a UUID extension or `gen_random_uuid()` default.
- `pdf_links.document_id` references `pdf_documents.id` with `ON DELETE CASCADE`.
  ORM `back_populates`, `delete-orphan`, and `passive_deletes` behavior stays in
  the existing models; the foreign key supplies database-level deletion.
- `uq_pdf_links_source` uniquely constrains `(document_id, platform, url)`.
- `ix_pdf_links_document_id` is a nonunique index on `document_id`. PostgreSQL
  also supplies the indexes backing the primary keys and unique constraint.

Then run the read-only metadata comparison below on this baseline version of the
models. It checks types, nullability, foreign keys, indexes, unique constraints,
and server defaults, and ignores unrelated tables. This supports the manual
inspection; review both before stamping.

```bash
.venv/bin/python - <<'PY'
from pprint import pprint
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from core.database import Base, get_engine
from core.model_registry import load_models

load_models()

def include_object(obj, name, type_, reflected, compare_to):
    return type_ != "table" or name in {"pdf_documents", "pdf_links"}

with get_engine().connect() as connection:
    context = MigrationContext.configure(connection, opts={
        "compare_type": True,
        "compare_server_default": True,
        "include_object": include_object,
    })
    differences = compare_metadata(context, Base.metadata)
    pprint(differences)
    if differences:
        raise SystemExit("Schema differs: investigate before stamping.")
PY
```

Only after the comparison returns `[]` **and** manual inspection confirms
equivalence, mark the baseline as already applied:

```bash
.venv/bin/alembic stamp 0001_pdf_baseline
.venv/bin/alembic current
.venv/bin/alembic upgrade head
.venv/bin/alembic check
```

Stamping records the revision in `alembic_version`; it does not repair tables or
apply the baseline DDL. Any mismatch must be investigated and reconciled with a
reviewed, data-preserving change before adopting this baseline. Never hide a
mismatch by stamping. After adoption, use `alembic upgrade head` normally for
future migrations. Future revisions can be prepared with
`.venv/bin/alembic revision --autogenerate -m "describe the schema change"` and
must be reviewed before application. `downgrade base` deletes PDF tables and data
and is suitable only for disposable databases, not the adoption procedure.

## Verification

The offline migration test runs without PostgreSQL. The PostgreSQL tests cover
fresh upgrades, model equivalence, downgrade/re-upgrade, verified legacy-schema
stamping without data loss, uploads/listing, uniqueness, foreign keys, and cascade
deletion. They use a unique temporary schema per test and remove that schema
afterward. Use a dedicated test database and an account allowed to create schemas:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_pdf_migrations.py -q
```

Without `PDF_TEST_DATABASE_URL`, PostgreSQL tests explicitly skip;
they never fall back to the application's `DATABASE_URL`.

Historical revision 0005 tests cover its nullable column, omitted and Unicode
values, upgrades of existing documents, and downgrade/re-upgrade without losing
document or link data. These tests do not represent the current API contract:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_pdf_full_name_migrations.py -q
```

Those tests target the historical revision 0005 using reflected columns.
Identifier migration and backfill tests target the current head:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_pdf_identifier_migrations.py -q
```

Scraping model, repository, and migration tests use the same disposable-schema
fixture and environment variable. Run them with:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_scrape_models.py tests/test_scrape_repository.py tests/test_scrape_schemas.py tests/test_scrape_migrations.py -q
```

For a database already at `0001_pdf_baseline`, use `.venv/bin/alembic upgrade head`
to add `scrape_results`. Do not stamp the second revision to bypass its table
creation. A downgrade to `0001_pdf_baseline` removes only scraping results; it
retains PDF documents and links. Downgrade tests run only in disposable schemas.

For a database at `0003_document_ai_analyses`, run `.venv/bin/alembic upgrade head`
to create `document_evaluations`; do not stamp the fourth revision. Its downgrade
to `0003_document_ai_analyses` removes only the evaluation table and its indexes,
preserving PDF, scraping, and CV-analysis records. Only exercise that downgrade
in a disposable database: it deletes evaluation history.

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_evaluation_migrations.py tests/test_evaluation_repository.py -q
```

## Historical CV-analysis storage

The CV-only application workflow and its endpoints are retired. Revision
`0003_document_ai_analyses`, the `document_ai_analyses` table, and its minimal ORM
mapping remain to preserve existing rows and an accurate migration chain.
Application services and repositories no longer access that table. Retiring the
feature requires no migration; do not drop it or edit historical revisions.
Candidate evaluations continue to use `document_evaluations` from revision 0004.
