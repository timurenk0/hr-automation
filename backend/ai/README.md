# AI feature package

```text
ai/
├── __init__.py
├── models.py
├── schemas.py
├── repository.py
├── service.py
├── dependencies.py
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
available. `schemas.py` and `prompts.py` own the output contract and instructions.

`dependencies.py` assembles `OpenAIProvider` and `AIService` using the configured
model and shared client. The application lifespan still initializes the optional
client only for a nonblank key and closes it on shutdown. Requesting the client
when unavailable raises HTTP 503. `router.py` contains an empty `APIRouter` for
future endpoints; no AI endpoint or new request/response contract is introduced.
The CLI has been retired; callers use the service directly or dependency injection.

## Persistence

`DocumentAIAnalysis` stores completed `CVAnalysis` results in
`document_ai_analyses`. Generation (`AIService` / `OpenAIProvider`) remains
independent of persistence. There is no AI HTTP endpoint or automatic
analysis during PDF upload or scraping.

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
`"1"` in their respective prompt/schema modules. Callers supply both versions
and the actual generation model explicitly. Bump the appropriate constant when
the prompt or output contract changes. The repository does not read application
settings or contact OpenAI.

For an already-generated `analysis` and persisted `document_id`:

```python
from ai.prompts import CV_ANALYSIS_PROMPT_VERSION
from ai.repository import DocumentAIAnalysisRepository
from ai.schemas import CV_ANALYSIS_SCHEMA_VERSION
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
a transaction open during generation. This persistence slice adds no orchestration
service or FastAPI dependencies for analysis storage.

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
