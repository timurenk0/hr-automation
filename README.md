# HR Automation

Upload CV PDFs, extract and store their text and links, optionally scrape linked
GitHub and LinkedIn profiles, and evaluate a candidate against a job description.
The backend generates job-specific criteria with OpenAI and calculates the final
score in Python. Documents, scraping outcomes, evaluations, and evaluation input
snapshots are persisted in PostgreSQL.

The backend workflow is available through FastAPI. The React frontend currently
supports PDF upload, listing, and document details; its candidate details and AI
score panels still contain placeholders. Scraping and evaluation are available
through the API rather than completed frontend controls.

## Stack and structure

- **Backend:** Python 3.12, FastAPI, Pydantic, synchronous SQLAlchemy, Alembic.
- **Database:** PostgreSQL 17, including JSONB provider payloads and evaluations.
- **Integrations:** GitHub API, LinkedIn through Apify, OpenAI Structured Outputs.
- **Frontend:** React 19, TypeScript, Vite, Material UI, Tailwind CSS, TanStack Query.
- **Development:** Docker Compose, pytest, Pyright, ESLint.

```text
backend/
├── main.py                 # FastAPI application and lifespan registration
├── core/                   # Settings, database resources, errors, model registry
├── routes/                 # /api router aggregation and health endpoint
├── pdf/                    # Parsing, identifiers, persistence, PDF endpoints
├── scraper/                # URL classification, adapters, persistence, orchestration
├── ai/                     # Context, two-stage generation, scoring, persistence, API
├── migrations/             # Explicit Alembic revisions
└── tests/                  # Unit, API, PostgreSQL, and mocked-provider tests
frontend/
└── src/                    # PDF interface, API client, generated API types
docker-compose.yml
.env.example
```

Feature packages separate HTTP routes, dependency construction, application
services, repositories, SQLAlchemy models, and Pydantic schemas. Repositories
perform queries without committing. Services own transactions. Provider adapters
remain independent of HTTP requests and database sessions.

## Quick start with Docker

Install Docker with Compose, then run these commands from the repository root:

```bash
cp .env.example .env
```

Edit `.env`: replace the PostgreSQL password in both `POSTGRES_PASSWORD` and
`DATABASE_URL`. Keep the database hostname as `db` for Compose. Add provider keys
only for the integrations you intend to use.

```bash
docker compose up --build -d
docker compose exec backend alembic upgrade head
```

**Migrations are required and do not run automatically.** Apply them before using
the API. Compose waits for PostgreSQL to become healthy, but that does not create
the application tables. If the database already contains tables created before
Alembic, follow the [existing-database adoption guide](backend/migrations/README.md#existing-tables-created-before-alembic)
instead of blindly upgrading or stamping a revision.

| Service | Address |
| --- | --- |
| Frontend | <http://localhost:5173> |
| Backend | <http://localhost:8000> |
| Interactive API documentation | <http://localhost:8000/docs> |
| OpenAPI schema | <http://localhost:8000/openapi.json> |
| PostgreSQL | `localhost:5432` |

```bash
docker compose logs -f backend
docker compose stop
```

Compose uses development servers with source mounts and reload. PostgreSQL data
is retained in the `postgres_data` named volume. This configuration is intended
for development.

## Configuration

The backend reads environment variables or the repository-root `.env` file.
Environment variables take precedence. Settings are cached per process; restart
the backend after changing them. For Compose environment changes, recreate the
container with `docker compose up -d --force-recreate backend`.

| Variable | Purpose / default |
| --- | --- |
| `DATABASE_URL` | Required SQLAlchemy URL: `postgresql+psycopg://user:password@host:5432/database` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Initialize the Compose PostgreSQL service |
| `APIFY_TOKEN` | Optional; required when executing LinkedIn scraping |
| `OPENAI_API_KEY` | Optional; required when generating a new evaluation |
| `OPENAI_MODEL` | Generation model; default `gpt-5.4` |
| `AI_MAX_RETRIES` | SDK retries per stage; default `1` |
| `AI_MAX_CONCURRENT_REQUESTS` | Shared active SDK calls per process; default `4` |
| `AI_GENERATION_DEADLINE_SECONDS` | Combined generation deadline; default `90` seconds |
| `AI_CONNECT_TIMEOUT_SECONDS`, `AI_READ_TIMEOUT_SECONDS`, `AI_WRITE_TIMEOUT_SECONDS`, `AI_POOL_TIMEOUT_SECONDS` | SDK transport timeouts; defaults `5`, `60`, `10`, `5` seconds |
| `AI_RUBRIC_MAX_INPUT_TOKENS`, `AI_ASSESSMENT_MAX_INPUT_TOKENS` | Conservative input budgets; defaults `32768`, `131072` |
| `AI_RUBRIC_MAX_OUTPUT_TOKENS`, `AI_ASSESSMENT_MAX_OUTPUT_TOKENS` | Actual output token caps; defaults `4096`, `8192` |
| `PDF_TEST_DATABASE_URL` | Optional dedicated PostgreSQL database for integration tests |

PDF operations require neither provider key. GitHub scraping does not require an
Apify key. Saved evaluations and matching evaluation cache hits remain available
without an OpenAI key. Missing LinkedIn credentials become controlled per-link
failures when scraping is requested.

Keep credentials in environment variables or untracked `.env` files. The Apify
credential previously committed to this project must be revoked and replaced
before live use. See [.env.example](.env.example) for all settings and
[the AI guide](backend/ai/README.md) for budget and timeout details.

## PDF, scraping, and evaluation flow

1. **Upload:** Parse the PDF once, extract text and clickable HTTP(S) links,
   deduplicate validated URL identities, and persist the document and links in
   one transaction. Uploads are limited to 10 MiB.
2. **Scrape, optionally:** Explicitly select all saved links or a subset. The
   registry validates complete URLs before selecting GitHub profiles/repos or
   LinkedIn personal profiles. Unsupported links are skipped. Successful payloads
   are cached; failed refreshes retain the last successful data and timestamp.
3. **Build context:** Load the full normalized PDF text and eligible cached
   profile data. Select professional provider fields deterministically while
   retaining source UUIDs, URLs, timestamps, and freshness metadata. Original
   scraper payloads remain unchanged. Evaluation does not trigger new scraping.
4. **Generate a rubric:** Send only the complete job description to OpenAI.
   Validate criterion IDs, mandatory flags, and finite weights totaling 100.
5. **Assess the candidate:** Send the validated rubric and candidate context in
   a second structured-output request. Validate criterion references and evidence
   quotations against the actual supplied sources.
6. **Score and save:** Calculate scores in Python, then persist an immutable
   evaluation with its context snapshot, input hashes, model, and version metadata.

The fixed score multipliers are `met = 1`, `partial = 0.5`, and `not_met = 0`.
Any `unknown` criterion makes the overall score `null`; assessment coverage is
reported separately as the percentage of criterion weight assessed. Missing
evidence is not automatically treated as an unmet qualification.

A generation cache miss uses **two logical provider calls**; a cache hit uses
zero. The cache includes the document, normalized job description, projected
candidate context, configured model, and prompt/schema versions. `refresh: true`
creates a new historical evaluation rather than overwriting an existing one.

Blocking database phases run in worker threads with their own sessions. Read
sessions close before network execution; persistence uses a fresh transaction.
Failed or cancelled generation does not save a partial evaluation. The lifespan
manages the optional shared OpenAI client, concurrency limiter, and database pool.

## HTTP API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Process health; does not test database connectivity |
| `POST` | `/api/upload-pdf` | Multipart PDF upload; returns persisted document, HTTP 201 |
| `GET` | `/api/pdf` | Document summaries and links, newest first; excludes text |
| `GET` | `/api/pdf/{document_id}` | Document metadata, extracted text, and links |
| `POST` | `/api/pdf/{document_id}/scrape` | Execute selected scraping and wait for persistence |
| `GET` | `/api/pdf/{document_id}/scrape` | Read saved scraping states without provider calls |
| `POST` | `/api/pdf/{document_id}/evaluations` | Generate or reuse a job-specific evaluation |
| `GET` | `/api/pdf/{document_id}/evaluations` | List saved evaluations, newest first |
| `GET` | `/api/pdf/{document_id}/evaluations/{evaluation_id}` | Retrieve a saved evaluation for this document |

Document responses include a persisted `identifier`: a display label selected
from a prominent PDF heading, with the filename as fallback. It is not a verified
person's name. Document and link references use database UUIDs. Extracted platform
values are `github`, `linkedin`, or `other`; provider support is determined
independently from the full URL.

### Example requests

Upload a PDF and copy its returned `id`:

```bash
curl -F 'pdf=@/path/to/cv.pdf' http://localhost:8000/api/upload-pdf
curl http://localhost:8000/api/pdf

DOCUMENT_ID='replace-with-the-returned-document-uuid'
```

Optionally scrape all links:

```bash
curl -X POST "http://localhost:8000/api/pdf/$DOCUMENT_ID/scrape" \
  -H 'Content-Type: application/json' \
  -d '{"link_ids":"all","refresh":false}'
```

For a subset, send `{"link_ids":["<saved-link-uuid>"],"refresh":false}`.
The selection is required: omission, `null`, empty arrays, other strings, invalid
UUIDs, unknown fields, and nonboolean `refresh` values return HTTP 422. Duplicate
IDs retain their first-occurrence order; every selected link must belong to the
document. Mixed provider successes and failures still return HTTP 200 after
successful persistence.

Evaluate against a job description, then read the saved history:

```bash
curl -X POST "http://localhost:8000/api/pdf/$DOCUMENT_ID/evaluations" \
  -H 'Content-Type: application/json' \
  -d '{"job_description":"Python backend developer with PostgreSQL experience.","refresh":false}'

curl "http://localhost:8000/api/pdf/$DOCUMENT_ID/evaluations"
```

Evaluation responses include `id`, `document_id`, `job_description`,
`result` (criteria, assessments, summary, score, and `assessment_coverage`),
`candidate_context`, hashes, model/version metadata, and `created_at`.

Errors use `{"error":{"code":"...","message":"...","details":[]}}`.
Missing documents/evaluations return 404; invalid requests return 422;
oversized AI inputs return 413; unavailable AI generation returns 503;
generation timeouts return 504; provider rate limits return 429. Provider,
structured-output, and semantic-validation failures have distinct controlled
502 errors. Storage failures return controlled server errors rather than unsaved
successful results. See `/docs` for complete typed contracts.

## Local development without containers

Use Python 3.12 and a running PostgreSQL database. Copy `.env.example` to `.env`
and set `DATABASE_URL` to use `localhost` rather than the Compose-only `db` host.
From the repository root:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
alembic upgrade head
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

For frontend development, use Node.js 24 and run from `frontend/`:

```bash
npm ci
npm run dev
```

The Vite `/api` proxy currently targets `http://backend:8000`, which resolves
inside Compose. When running Vite directly on your machine, change that target
in [frontend/vite.config.ts](frontend/vite.config.ts) to
`http://localhost:8000`. Uploads use relative `/api` requests, so setting
`VITE_API_URL` alone does not replace this proxy requirement.

Regenerate frontend API types while the backend is running:

```bash
npm run generate:api
```

## Verification

From `backend/`, after installing development requirements:

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/pyright --pythonpath .venv/bin/python .
```

External providers are mocked in tests. PostgreSQL-specific tests skip unless
`PDF_TEST_DATABASE_URL` is configured. Use a dedicated disposable database and a
role allowed to create schemas; fixtures create and remove isolated schemas.
Tests never fall back to `DATABASE_URL` for these integration checks.

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test_user:test_password@localhost:5432/hr_automation_test' \
  .venv/bin/python -m pytest tests -q
```

From `frontend/`:

```bash
npm run lint
npm run build
```

An optional synthetic AI benchmark runs from `backend/`:

```bash
.venv/bin/python -m tests.benchmark_ai_concurrency
```

It uses mocked provider transports and simulated delays. Its latency measurements
are local orchestration measurements, not live OpenAI performance or billing data.

## Operational limits and further documentation

- Scraping and evaluation complete within the HTTP request; there are no job IDs,
  background workers, or polling endpoints. Client/proxy timeouts still apply.
- The AI semaphore is per process and holds a permit during SDK retries. Waiting
  counts toward the combined generation deadline. It does not enforce RPM/TPM or
  limit the number of waiting jobs.
- Input budgets use a conservative UTF-8 byte estimate including instructions and
  schema overhead, not an exact tokenizer count. Oversized inputs are rejected
  without silently truncating job requirements or candidate evidence.
- Concurrent requests can duplicate provider work before a cache is populated;
  no distributed lock is implemented.
- CV-only `/analyze` and `/analysis`, the old `/api/pdf-parsed` endpoint, and the
  AI CLI are retired. Historical AI-analysis storage remains preserved.

Detailed guides:

- [Backend setup and contracts](backend/README.md)
- [PDF parsing and document identifiers](backend/pdf/README.md)
- [Scraping providers and retention behavior](backend/scraper/README.md)
- [AI context, generation, scoring, caching, and reliability](backend/ai/README.md)
- [Migrations and existing-database adoption](backend/migrations/README.md)
