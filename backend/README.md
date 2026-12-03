# Backend

FastAPI backend for uploading CV PDFs, storing extracted text and links in
PostgreSQL, and scraping saved GitHub and LinkedIn links. Python 3.12 is used in
the Docker image.

## Current status

- PDF upload, document listing, and document detail APIs persist and read data
  through SQLAlchemy. Documents and their links receive persistent UUIDs.
- Scraping APIs execute providers, cache their results in PostgreSQL, and expose
  saved outcomes without running providers again.
- Alembic manages the PDF, scraping, AI-analysis, and evaluation tables. Startup does not create tables
  or apply migrations.
- AI endpoints evaluate candidates against a supplied job description, reuse
  matching persisted evaluations, and support refresh. Saved evaluations remain
  available without OpenAI credentials.
  See [AI workflow and persistence](ai/README.md) for metadata and transaction rules.
- A read-only candidate-context builder combines PDF text and cached GitHub/LinkedIn
  payloads with source provenance. Job-evaluation endpoints use that context,
  generate job criteria and candidate assessments in two sequential AI requests, calculate scores in
  Python, and persist the evaluation and input snapshot. See the
  [evaluation API](ai/README.md#evaluation-http-workflow) for request and cache semantics.

The document listing endpoint is **`GET /api/pdf`**. The old `/api/pdf-parsed`
endpoint and its in-memory storage have been removed. The frontend now uses
`GET /api/pdf` and document detail through its typed API client, and uploads with
the multipart `pdf` field. Candidate identity and AI score panels still contain
placeholder values; scraping and evaluation controls are not yet integrated.

## Local setup

From the repository root, copy `.env.example` to `.env` and fill in the
PostgreSQL settings. Settings are read from environment variables or that root
`.env`, even when commands run from `backend/`.

| Setting | Purpose |
| --- | --- |
| `DATABASE_URL` | Required SQLAlchemy URL, using `postgresql+psycopg://user:password@host:5432/database` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Configure PostgreSQL when using Docker Compose |
| `APIFY_TOKEN` | Required only for live LinkedIn scraping |
| `OPENAI_API_KEY` | Optional shared AI client; missing or blank values disable it |
| `AI_MAX_RETRIES` | OpenAI SDK retries per request; default 1, range 0–10 |
| `AI_MAX_CONCURRENT_REQUESTS` | SDK calls in flight per process; default 4, positive integer |
| `AI_CONNECT_TIMEOUT_SECONDS`, `AI_READ_TIMEOUT_SECONDS`, `AI_WRITE_TIMEOUT_SECONDS`, `AI_POOL_TIMEOUT_SECONDS` | SDK timeouts; defaults 5, 60, 10, and 5 seconds |
| `AI_GENERATION_DEADLINE_SECONDS` | One generation deadline across both stages and SDK retries; default 90 seconds |
| `AI_RUBRIC_MAX_INPUT_TOKENS`, `AI_ASSESSMENT_MAX_INPUT_TOKENS` | Independent conservative input estimates; defaults 32768 and 131072 |
| `AI_RUBRIC_MAX_OUTPUT_TOKENS`, `AI_ASSESSMENT_MAX_OUTPUT_TOKENS` | Independent SDK output caps; defaults 4096 and 8192 |

For a backend running on your machine, use `localhost` as the database host.
For the Compose backend, use the database service name `db`. The application
uses `DATABASE_URL`; separate `POSTGRES_HOST` and `POSTGRES_PORT` values do not
construct that URL automatically. Include `+psycopg` in the URL: a bare
`postgresql://` selects psycopg2, which is not installed by `requirements.txt`.

From `backend/`, create and activate a virtual environment, then install dependencies:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

`requirements-dev.txt` includes `requirements.txt`, then adds `pytest` for tests
and `pyright[nodejs]` for type checking. For an application-only installation,
use `python -m pip install -r requirements.txt` instead.

All declared packages have exact versions matching the installed Python 3.12
environment. These pin direct dependencies; they are not a complete lockfile for
transitive dependencies. When updating versions, check dependency compatibility
and run the relevant tests before changing the pins.

Runtime requirements explicitly include `pydantic`, `starlette`, and `impit`
because application modules import them directly. `httpx` remains a runtime
dependency for provider requests, and Alembic remains available for deployment
migrations. `python-dotenv` supports environment-file loading. The unused
`scrapling`, `pyjwt`, and `email-validator` packages have been removed from the
dependency manifests; an existing virtual environment may still contain them.

Once PostgreSQL is running and `DATABASE_URL` points at a fresh database:

```bash
alembic upgrade head
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

For an existing database with tables created before Alembic, follow
[migration setup and existing-database adoption](migrations/README.md) before
running upgrades or stamping a revision. The current migrations create
`pdf_documents`, `pdf_links`, `scrape_results`, `document_evaluations`, and the
historical `document_ai_analyses` table.

To run the full stack instead, use these commands from the repository root:

```bash
docker compose up --build -d
docker compose exec backend alembic upgrade head
```

Compose waits for the PostgreSQL health check before starting the backend. This
confirms server availability; migrations must still be applied explicitly.

Compose builds the backend's `development` Docker target, which installs both
requirements files and retains automatic reload. A plain Docker build selects
the final `runtime` target, installs only `requirements.txt`, and starts Uvicorn
without reload:

```bash
docker build --target runtime -t hr-automation-backend ./backend
```

The backend is available at `http://localhost:8000`, with interactive API docs at
`http://localhost:8000/docs`. CORS allows the frontend at `http://localhost:5173`
and `http://127.0.0.1:5173`.

## HTTP API

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/` | Backend greeting |
| `GET` | `/api/health` | Returns `{"status": "OK"}`; does not check database connectivity |
| `POST` | `/api/upload-pdf` | Accepts multipart field `pdf`; persists and returns the document with HTTP 201 |
| `GET` | `/api/pdf` | Lists persisted document summaries as a top-level array |
| `GET` | `/api/pdf/{document_id}` | Returns a saved document, extracted text, and links |
| `POST` | `/api/pdf/{document_id}/scrape` | Scrapes selected saved links and waits for persistence |
| `GET` | `/api/pdf/{document_id}/scrape` | Reads saved scraping outcomes without executing providers or writing data |
| `POST` | `/api/pdf/{document_id}/evaluations` | Evaluates against a job description or reuses a matching saved evaluation; optional `refresh` |
| `GET` | `/api/pdf/{document_id}/evaluations` | Lists saved evaluations, newest first |
| `GET` | `/api/pdf/{document_id}/evaluations/{evaluation_id}` | Reads a specific saved evaluation belonging to the document |

Uploads are limited to 10 MiB. The service parses each upload once and saves the
document and links in one transaction. Upload and detail responses contain
`id`, `identifier`, `filename`, `content`, `created_at`, and `links`. Each link contains `id`,
`platform`, and `url`.

`identifier` is a required display label extracted from a prominent first-page
heading, with the filename as fallback. It is not a verified person's name or
identity. `filename` retains the original upload
name. Upload, list, and detail return the same persisted identifier; reads never
recompute it. Identifiers need not be unique; document URLs continue to use UUIDs.
See [heading selection and fallbacks](pdf/README.md). Apply migration
`0006_pdf_identifier` before deploying the updated application.

Listing returns the same document metadata and links without `content`, ordered
by `created_at DESC, id DESC`. Links are loaded in batches. An empty database
returns `[]`; listing does not parse PDFs or call scraping providers.

For example, upload and list documents with:

```bash
curl -F 'pdf=@/path/to/cv.pdf' http://localhost:8000/api/upload-pdf
curl http://localhost:8000/api/pdf
```

Scraping POST requests require an explicit selection. Send `{"link_ids": "all"}`
to select all links and reuse cached results:

```json
{
  "link_ids": "all",
  "refresh": false
}
```

For selected links, provide a nonempty UUID array. This example forces refresh:

```json
{
  "link_ids": ["4a439a69-278f-4a3c-9a8e-46819c0fd106"],
  "refresh": true
}
```

Missing or null `link_ids`, empty arrays, other strings, mixed invalid arrays,
and unknown fields return HTTP 422. `refresh` defaults to false and accepts only
a JSON boolean. Duplicate UUIDs are deduplicated in their first-occurrence order.
Use saved `links[].id` values from document detail. The interactive `/docs`
provides all-links, selected-links, and refresh-all request examples; see the
[rejected request examples](scraper/README.md#http-api) for invalid bodies.

Selected IDs must belong to the document. Provider failures are represented in
individual link results; a completed operation can still return HTTP 200.
Scraping runs within the request; there is no background job or job polling API.
See [the scraping guide](scraper/README.md) for response examples, cache and
retention rules, provider contracts, dependency overrides, and operational limits.

API errors use `{"error": {"code": "...", "message": "...", "details": []}}`.
Missing documents return 404, request validation failures return 422, persistence
failures return 500, and database availability errors return 503.

## Provider configuration and integration gaps

LinkedIn scraping loads `APIFY_TOKEN` when a run is requested. Missing credentials
produce a `MISSING_CREDENTIALS` link failure through the scraping service. PDF
operations and GitHub scraping do not require an Apify token. `apify-client`
is pinned to `2.4.0` in `requirements.txt`.

The Apify credential previously embedded in source must be treated as compromised:
revoke it and issue a replacement before live use. Removing it from source does
not remove it from Git history. Keep replacement tokens in environment variables
or an untracked `.env`.

AI credentials, model, retry, and timeout settings are declared
in `core/config.py`. The single lifespan registered in `main.py` creates the
cached database engine and, when a nonblank key is configured, a shared
`AsyncOpenAI` client in `app.state.openai_client`. Engine creation does not open a
database connection, verify connectivity, or run migrations. PDF and scraping
services continue to own their sessions and transactions.

Shutdown clears the shared AI state, closes the AI client, and disposes the
database pool. Database cleanup also runs if AI initialization or client shutdown
fails. AI workflow dependencies defer generation service construction until a
cache miss or refresh, allowing saved evaluations to be read without credentials.

`AIService.evaluate_candidate(job_description, context)` generates job-specific
criteria and weights from the job alone, then assesses candidate evidence against
the validated rubric in a second provider invocation. Python composes the outputs,
validates source quotations, and calculates the score and assessment coverage.
`DocumentAIWorkflow` builds candidate context from saved PDF text and eligible
cached GitHub/LinkedIn payloads, checks the versioned cache, and persists the scored
result and input snapshot. Professional provider fields are selected before
hashing, model input, and snapshot persistence; original scraper data is unchanged.
Historical evaluation snapshots remain readable as stored. The workflow closes worker-owned read sessions before
awaiting OpenAI, then saves new results in a separate write transaction.

POST requires `{"job_description": "Python developer", "refresh": false}`.
Refresh appends history. GET reads saved results without generation or writes.
Missing documents/evaluations return 404, invalid input returns 422, unavailable
generation returns 503. Generation timeouts return 504 and provider rate limits
return 429. Provider, structured-output, and semantic-validation failures return
distinct controlled 502 codes. Oversized complete stage inputs return controlled
413 errors without truncation. Input budgets include instructions and schema
overhead; estimates and actual provider usage are logged without source content.
See the AI guide for the conservative estimation policy. The deadline excludes database phases,
and cancelled/failed generation never persists a partial evaluation. A shared
process-local semaphore limits active SDK calls, including retries; waiting counts
toward the deadline. This is not RPM/TPM rate limiting or bounded admission. See
[the AI guide](ai/README.md) for contracts and dependency override points.

The CV-only `/analyze` and `/analysis` endpoints are retired and return HTTP 404.
Their generation prompt, schemas, repository, and workflow methods have been
removed. The historical table and migration are preserved, with a minimal ORM
mapping for schema consistency; there are no application read/write paths for
those old rows. The CLI remains retired.

AI baseline stabilization removed the unused `PDFDocument.ai_analysis` mapping
and premature PDF response field. The checked-in migrations never created that
column; no database column drop is needed. Revision `0003_document_ai_analyses`
creates a separate table for analysis results and provenance. Any manually added
`ai_analysis` column and its data remain untouched; the migration does not infer
missing provenance or automatically copy legacy JSON into the new table.

Revision `0004_document_evaluations` adds separate append-only job evaluations;
PDF and scraping contracts remain unchanged; CV-only analysis has been retired. Apply it
explicitly with `.venv/bin/alembic upgrade head` from `backend/`. Evaluations are
available through POST/GET `/api/pdf/{document_id}/evaluations` and GET
`/api/pdf/{document_id}/evaluations/{evaluation_id}`. Saved evaluations and cache
hits remain readable without OpenAI credentials. Evaluation never starts scraping.

## Tests and type checking

`core.model_registry.load_models()` explicitly imports the PDF, scraping, and AI
models into the shared SQLAlchemy registry and metadata. Application
startup, Alembic, and test setup call it before ORM use. Standalone scripts should
also call it before using relationships or `Base.metadata`. Add new model modules
to this function; it does not create tables, run migrations, or open connections.

From `backend/`, with `.venv` active and `requirements-dev.txt` installed:

```bash
python -m pytest tests -q
pyright --pythonpath .venv/bin/python .
```

- `python -m pytest` runs pytest with the current Python environment.
- `tests` selects the test directory; `-q` reduces output verbosity.
- Pyright checks code without executing it, using `.venv/bin/python` to resolve
  the environment and installed packages. `.` selects the current directory.

Tests mock external providers and do not run paid Actors or live GitHub API
requests. PostgreSQL integration tests skip unless `PDF_TEST_DATABASE_URL` is
set. Use a dedicated test database and a role allowed to create schemas; tests
create and remove a unique temporary schema and never fall back to the
application's `DATABASE_URL`.

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  python -m pytest tests -q
```

See [the migration guide](migrations/README.md) and
[the scraping guide](scraper/README.md) for targeted integration checks.
