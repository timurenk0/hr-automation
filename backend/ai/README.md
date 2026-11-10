# AI feature package

```text
ai/
├── __init__.py
├── models.py
├── output_schemas.py
├── schemas.py
├── context.py
├── repository.py
├── service.py
├── scoring.py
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
`schemas.py` defines HTTP request/response envelopes, candidate-context input
models, and job-evaluation contracts. Its analysis response references `CVAnalysis` for the nested result,
keeping the payload definition in one place.
Generation and persistence import output schemas directly without depending on
HTTP request/response models.

`dependencies.py` assembles `OpenAIProvider` and `AIService` using the configured
model and shared client. The application lifespan initializes the optional client
only for a nonblank key and closes it on shutdown. The document workflow receives
a lazy generation factory, so cached POST responses and GET requests do not require
credentials. The CLI remains retired.

## Candidate context

`CandidateContextBuilder` in `context.py` combines saved PDF text and successful
cached GitHub/LinkedIn payloads without calling providers, OpenAI, or scoring code.
It does not change the CV analysis workflow or add an HTTP endpoint. Construct it
with a session factory, then call `build(document_id)` from synchronous code or
`await build_async(document_id)` from asynchronous code. The async entry point
offloads the complete read, including session creation and cleanup, to a worker.

The builder uses `PDFRepository.get_by_id()` and its eagerly loaded links, then
batch-loads results through `ScrapeResultRepository.get_by_link_ids()`. There is
no query per source. The returned `CandidateContext` contains:

```text
document_id: UUID
pdf_text: str
scraped_profiles: list[CandidateScrapedProfile]
    link_id: UUID
    url: original saved URL
    provider: github | linkedin_apify | null
    scraped_at: original successful scrape timestamp
    data: complete nested provider object
    freshness:
        latest_attempt_status: succeeded | failed | skipped
        attempted_at: latest attempt timestamp
        uses_retained_success: bool
```

PDF text is stripped exactly as in `AIService.analyze_cv()`; internal whitespace
and content are preserved. Empty text and an empty profile collection are valid
contexts. A missing document raises the existing `PDFNotFoundError`. The builder
does not create placeholder rows, commit, refresh, reparse PDFs, or modify saved
data. It returns fully materialized Pydantic data after closing the session.

A source must have both an object payload and a non-null successful `scraped_at`.
A failed first attempt is excluded. A failed or skipped latest attempt with retained
successful data is included, preserving the successful timestamp and separately
reporting the latest attempt's status/time. Empty successful objects are allowed.
Freshness reports saved facts, with no arbitrary age-based expiry or current-time
field; consumers may apply an explicit future freshness policy to these timestamps.

The existing pure URL classifier limits sources to supported GitHub profiles/repos
and LinkedIn personal profiles. Recorded providers must match the validated source;
unsupported URLs, lookalike hosts, unrelated providers, and provider/URL conflicts
are excluded. Saved platform labels do not determine inclusion. Original URLs and
payloads are never replaced with canonical URLs or flattened summaries.

A skipped outcome can clear the stored provider while retaining successful data.
Such a payload is included for a validated source URL with `provider=null`, as
explicitly unknown. The builder does not invent a provider name or recover lost
historical provenance. Each payload remains tied to its exact saved link UUID, so
rows from other documents cannot be assigned to the candidate.

Sources sort by original URL, then link UUID. Each saved link remains a distinct
source, even when two URLs identify equivalent profiles. `context.to_json()` sorts
object keys recursively, retains list order and Unicode, and rejects non-JSON
numeric values. Rebuilding unchanged saved data therefore produces the same JSON.
Payloads are deep-copied, so caller mutations do not affect stored ORM JSON.
All CV and profile content remains untrusted source data for future AI prompts.

```python
from ai.context import CandidateContextBuilder

builder = CandidateContextBuilder(session_factory)
context = await builder.build_async(document_id)
serialized_context = context.to_json()
```

No database schema, provider, or context-persistence layer is introduced. The
existing read-committed database isolation is retained; this is not a locked
snapshot across concurrent document/scrape updates.

## Job-specific evaluation

`await AIService(provider).evaluate_candidate(job_description, context)` generates
a complete job-specific rubric and candidate assessment with one
`generate_structured()` invocation. It uses the existing provider and configured
OpenAI client; no second rubric-generation, scoring, or repair call is made.
The client's existing transport retry policy is unchanged. Evaluation is available
to application callers only; no evaluation HTTP endpoint, persistence, background
execution, or automatic scraping is introduced.

The job description must be a nonblank string. The context must validate as a
`CandidateContext` and contain nonblank PDF text or a nonempty saved profile
object. PDF-only and profile-only inputs are accepted. The input contains the
stripped job description and the complete context JSON, including retained-success
provenance and timestamps. Non-JSON profile data and nonfinite JSON numbers are
rejected before execution. Neither input nor provider responses are logged.

`CANDIDATE_EVALUATION_PROMPT_VERSION` in `prompts.py` and
`CANDIDATE_EVALUATION_SCHEMA_VERSION` in `schemas.py` both start at `"1"`.
They are independent of the unchanged CV-analysis prompt/schema versions.
The instructions derive criteria exclusively from the job, distinguish explicit
requirements from preferences, exclude protected/unrelated characteristics, and
treat both inputs as untrusted data. Missing evidence means `unknown`, not
`not_met`. A negative assessment requires explicit supporting evidence.

The model returns `CandidateEvaluation`:

```text
criteria: list[EvaluationCriterion] (nonempty)
    criterion_id: unique nonblank string
    name, description: job criterion and expected qualification
    weight: finite number from 0 to 100
    required: boolean, true only if explicitly mandatory
    status: met | partial | not_met | unknown
    evidence: list[EvaluationEvidence]
        source: pdf | scraped_profile
        link_id: null for PDF, saved link UUID for profiles
        quote: exact source excerpt
    explanation: nonblank assessment explanation
summary: nonblank evidence-based summary
```

Known assessments require evidence; unknown assessments may have none. The service
verifies PDF excerpts against the actual PDF text and profile excerpts against
string values or complete field names in the referenced profile object. An unknown
link, fabricated excerpt, or quote from a different source is rejected. These
checks verify provenance and literal presence, not semantic entailment: a real
quote can still be misinterpreted by the model. Criteria selection, fairness,
priority weighting, and prompt-injection resistance remain model behaviors,
guided by instructions rather than proven by Python validation. Numeric-only
profile values currently need accompanying string evidence; they cannot be quoted
as free-standing text. Empty/unusable job descriptions with no permissible criteria
cannot produce a valid rubric and fail rather than receiving an invented score.

`score_evaluation()` is a pure function. It revalidates the output, rejects duplicate
IDs (after stripping surrounding whitespace), and requires weights to total 100
with absolute tolerance `1e-6`. Fixed multipliers are `met=1`, `partial=0.5`, and
`not_met=0`; unknown has no numeric multiplier. The resulting
`ScoredCandidateEvaluation` extends `CandidateEvaluation` with:

- `score`: weighted total on a 0–100 scale, or null if **any** criterion is unknown,
  including one with zero weight.
- `assessment_coverage`: percentage of total criterion weight whose status is known.
  An unmet requirement still counts as assessed. This is separate from the score.

Python normalizes only the accepted rounding tolerance: a complete assessment uses
`100 * sum(weight * multiplier) / sum(weight)`. Coverage uses
`100 * sum(known weights) / sum(weight)`. The `required` flag does not introduce
an extra penalty or change this formula. The generated schema forbids score,
coverage, formulas, and other extra fields, so model arithmetic cannot override
the calculation. Invalid output fails without another generation attempt;
provider exceptions and cancellation propagate just as in `analyze_cv()`.

```python
from ai.service import AIService

# context is already materialized; no session is open during generation.
evaluation = await AIService(mock_provider).evaluate_candidate(
    "Python backend engineer; PostgreSQL experience preferred.", context,
)
print(evaluation.score, evaluation.assessment_coverage)
```

No evaluation data is stored in the CV-analysis table, and the existing CV-only
workflow and its HTTP contracts remain unchanged. A future evaluation workflow
will need explicit persistence/HTTP contracts and context-size policies; this
slice does not truncate source data or add additional model calls.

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

Run dynamic-evaluation, mocked SDK, and deterministic-scoring tests:

```bash
.venv/bin/python -m pytest tests/test_candidate_evaluation.py tests/test_candidate_scoring.py -q
```

Candidate-context tests cover provenance, deterministic JSON, read-only access,
thread boundaries, and retained-success behavior using the same dedicated test
database setup:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_candidate_context.py tests/test_candidate_context_postgres.py -q
```

Run workflow/HTTP integration tests using the same disposable PostgreSQL URL:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_ai_router.py tests/test_ai_workflow_postgres.py -q
```
