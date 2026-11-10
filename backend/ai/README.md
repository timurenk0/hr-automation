# AI feature package

```text
ai/
├── __init__.py
├── models.py
├── output_schemas.py
├── schemas.py
├── repository.py
├── service.py
├── workflow.py
├── dependencies.py
├── exceptions.py
├── provider.py
├── prompts.py
├── router.py
├── adapters/
│   ├── __init__.py
│   └── openai.py
└── README.md
```

`AIService.analyze_cv(text)` rejects empty or whitespace-only text, strips
surrounding whitespace, and awaits the injected `AIProvider.generate_structured()`
with `CV_ANALYSIS_INSTRUCTIONS` and the `CVAnalysis` schema. Internal whitespace
is preserved. Provider and schema-validation errors propagate to the caller.

`provider.py` defines `AIProvider` and the shared `OutputT` type variable.
`adapters/openai.py` implements the interface using `AsyncOpenAI.responses.parse()`
and returns `output_parsed`, raising `RuntimeError` when no structured output is
available. `output_schemas.py` owns `CVAnalysis`, its nested output models, and
`CV_ANALYSIS_SCHEMA_VERSION`; `prompts.py` owns the instructions and prompt version.
`schemas.py` defines the HTTP request/response envelopes. Its response references
`CVAnalysis` for the nested result, keeping the payload definition in one place.
Generation and persistence import output schemas directly without depending on
HTTP request/response models.

`dependencies.py` assembles `OpenAIProvider` and `AIService` using the configured
model and shared client. The application lifespan initializes the optional client
only for a nonblank key and closes it on shutdown. The document workflow receives
a lazy generation factory, so cached POST responses and GET requests do not require
credentials. The CLI remains retired.

## Document workflow and HTTP API

`DocumentAIWorkflow` in `workflow.py` coordinates the existing PDF repository,
analysis repository, and generation service. `router.py` is registered under the
application's `/api` prefix with these request-bound operations:

| Method and path | Behavior |
| --- | --- |
| `POST /api/pdf/{document_id}/analyze` | Return an exact cache match or await generation and persistence |
| `GET /api/pdf/{document_id}/analysis` | Return the latest saved analysis without generation or writes |

POST accepts an omitted body, `{}`, or `{"refresh": false}` for ordinary cache
reuse. Send `{"refresh": true}` to force generation and create a new row. Both
operations return HTTP 200 and the `DocumentAIAnalysisRead` schema:

```text
id: UUID
document_id: UUID
result: CVAnalysis
source_hash: str
model_name: str
prompt_version: str
schema_version: str
created_at: timezone-aware datetime
```

The response contains real persisted IDs and timestamps. A cache hit returns the
same record without changing its creation time. POST compares the stripped saved
PDF text hash, configured model, and current prompt/schema versions. GET returns
the latest record regardless of whether it matches current text/model/version
settings. A failed refresh leaves the previous result available through GET;
failures do not create analysis rows.

Each database phase runs through `anyio.to_thread.run_sync`. The read worker opens
its session, verifies the document, strips the saved text, and loads any cache
match. Only text and typed response data leave the worker; ORM objects and
sessions do not cross threads. The read session closes before the generation
factory is invoked and before OpenAI is awaited. A fresh write worker creates,
validates, and commits the new record once. Any write failure rolls back and
propagates a controlled storage error. GET uses only a read worker. `AIService`
and `OpenAIProvider` remain independent of HTTP and persistence.

The existing application error envelope remains
`{"error": {"code": "...", "message": "...", "details": []}}`:

| Condition | HTTP/code |
| --- | --- |
| Missing PDF document | 404 `PDF_NOT_FOUND` |
| Existing document without saved analysis, on GET | 404 `AI_ANALYSIS_NOT_FOUND` |
| Empty or whitespace-only saved text, on POST | 422 `AI_EMPTY_TEXT` |
| Invalid UUID, JSON, or refresh value | 422 `REQUEST_VALIDATION_FAILED` |
| Generation needed but shared client unavailable | 503 `AI_UNAVAILABLE` |
| Generation/structured-output failure | 502 `AI_GENERATION_FAILED` |
| Database unavailable | 503 `PDF_DATABASE_UNAVAILABLE` |
| Persistence failure | 500 `PDF_PERSISTENCE_FAILED` |

Storage codes reuse the application's existing database-error translation.
Provider exception types are logged without messages, credentials, or CV text.
Cancellation propagates rather than becoming a generation failure. There are no
route-level retries or background jobs; long generation remains subject to HTTP
client/proxy/server timeouts. Cancellation during an active write worker may occur
after generation has completed; a disconnected client must not assume no commit
occurred. Concurrent cache misses may each generate and save a row, consistent
with the existing append-only persistence contract.

Tests can override `get_document_ai_workflow`, `get_ai_session_factory`, or
`get_ai_generation_factory`. The latter returns a callable producing `AIService`;
it must not raise for missing credentials or execute generation until called.
Direct `get_ai_service`/`get_ai_provider` dependencies remain available for
generation-only callers. The lazy workflow constructs them after a cache miss;
override the workflow's generation factory when mocking this path.

## Persistence

`DocumentAIAnalysis` stores completed `CVAnalysis` results in
`document_ai_analyses`. Generation (`AIService` / `OpenAIProvider`) remains
independent of persistence; `DocumentAIWorkflow` coordinates them explicitly.
There is no automatic analysis during PDF upload or scraping.

| Column | Storage |
| --- | --- |
| `id` | UUID primary key, application-generated `uuid4` |
| `document_id` | Required UUID foreign key to `pdf_documents.id`, `ON DELETE CASCADE` |
| `result` | Required PostgreSQL JSONB, serialized `CVAnalysis` |
| `source_hash` | Required 64-character SHA-256 hexadecimal digest |
| `model_name` | Required model identifier, up to 255 characters |
| `prompt_version` | Required prompt version, up to 50 characters |
| `schema_version` | Required output schema version, up to 50 characters |
| `created_at` | Required timezone-aware timestamp, database `now()` default |

Multiple analyses per document and per identical cache key are allowed. Creation
always inserts a new row. `get_latest_for_document()` and `find_by_cache_key()`
order by `created_at DESC, id DESC`, returning one row or `None`. The UUID order
is a deterministic tie-breaker, not the actual completion order of tied attempts.
Separate composite indexes support these queries; their document-ID prefixes
also support foreign-key deletion lookups. No unique cache constraint or upsert
is introduced. Concurrent cache misses can produce multiple valid rows; lookup
returns the newest one by the same ordering rule.

`DocumentAIAnalysisRepository` receives an existing synchronous SQLAlchemy
session. `create()` serializes using `CVAnalysis.model_dump(mode="json")` and
flushes to obtain the UUID and creation time; it never commits or rolls back.
The caller owns the transaction. SQLAlchemy constraint errors propagate, and
the caller must roll back a failed flush. Unknown document UUIDs are rejected
by PostgreSQL's foreign key. Deleting a PDF deletes its dependent analyses.

Read methods return ORM records, following the existing repository convention.
`deserialize_result(record)` uses `CVAnalysis.model_validate(record.result)` and
returns an independent Pydantic result usable after closing the session. Invalid
stored payloads raise `ValidationError`. It validates against the current
schema; future incompatible schema versions will need an explicit reader or
data conversion rather than silently accepting incompatible JSON.

`hash_source_text()` hashes the exact UTF-8 input with no Unicode or whitespace
normalization. Pass the text actually submitted to the model. The service
submits `cv_text.strip()`, so callers should hash that same stripped text; changing
internal whitespace or Unicode normalization produces a different cache key.
The text itself is not duplicated in the analysis table.

`CV_ANALYSIS_PROMPT_VERSION` and `CV_ANALYSIS_SCHEMA_VERSION` currently equal
`"1"` in `prompts.py` and `output_schemas.py`, respectively. Callers supply both
versions and the actual generation model explicitly. Bump the appropriate constant when
the prompt or output contract changes. The repository does not read application
settings or contact OpenAI.

For an already-generated `analysis` and persisted `document_id`:

```python
from ai.prompts import CV_ANALYSIS_PROMPT_VERSION
from ai.repository import DocumentAIAnalysisRepository
from ai.output_schemas import CV_ANALYSIS_SCHEMA_VERSION
from core.database import SessionLocal, get_engine
from core.model_registry import load_models

load_models()
# Complete generation before opening this session. model_input is the exact
# text sent to the model, and generation_model is its configured identifier.
with SessionLocal(bind=get_engine()) as session:
    with session.begin():
        saved = DocumentAIAnalysisRepository(session).create(
            document_id,
            analysis=analysis,
            analyzed_text=model_input,
            model_name=generation_model,
            prompt_version=CV_ANALYSIS_PROMPT_VERSION,
            schema_version=CV_ANALYSIS_SCHEMA_VERSION,
        )
        analysis_id = saved.id
```

An asynchronous application service should offload each complete synchronous
database phase using the existing `anyio.to_thread.run_sync` pattern. Construct
and close the session inside that phase, and never share it across tasks or keep
a transaction open during generation. `DocumentAIWorkflow` follows this pattern;
the repository remains usable independently by other callers.

From `backend/`, apply the explicit migration with:

```bash
.venv/bin/alembic upgrade head
.venv/bin/alembic check
```

Revision `0003_document_ai_analyses` depends on `0002_scrape_results`. Its downgrade
removes only its own table/indexes; existing PDF and scraping records remain.
No legacy `PDFDocument.ai_analysis` column is created or dropped. Existing manually
added legacy data is preserved without an automatic, potentially lossy transfer.

Run PostgreSQL tests against a dedicated disposable database:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_ai_repository.py tests/test_ai_migrations.py -q
```

Run service, adapter, dependency, and lifecycle tests with mocked providers:

```bash
.venv/bin/python -m pytest tests/test_ai_service.py tests/test_ai_provider.py tests/test_ai_dependencies.py tests/test_lifespan.py -q
```

Run workflow/HTTP integration tests using the same disposable PostgreSQL URL:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_ai_router.py tests/test_ai_workflow_postgres.py -q
```
