# AI feature package

```text
ai/
├── __init__.py
├── models.py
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

`AIService.evaluate_candidate(job_description, context)` is the only AI generation
operation. The document workflow combines persisted PDF text and cached profile
payloads, checks the evaluation cache, generates and scores when needed, and saves
an immutable evaluation. It never performs a separate CV-extraction AI call.

`provider.py` defines `AIProvider` and the shared `OutputT` type variable.
`adapters/openai.py` uses `AsyncOpenAI.responses.parse()` and returns
`output_parsed`, raising `RuntimeError` when structured output is unavailable.
`schemas.py` owns candidate inputs, evaluation outputs, and HTTP contracts;
`prompts.py` owns evaluation instructions and the independent prompt version.

`dependencies.py` assembles `OpenAIProvider` and `AIService` using the configured
model and shared client. The application lifespan initializes the optional client
only for a nonblank key and closes it on shutdown. The document workflow receives
a lazy generation factory, so cached POST responses and GET requests do not require
credentials. The CLI remains retired.

## Candidate context

`CandidateContextBuilder` in `context.py` combines saved PDF text and successful
cached GitHub/LinkedIn payloads without calling providers, OpenAI, or scoring code.
The evaluation workflow calls this builder before generation. Construct it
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
    data: selected nested professional provider fields
    freshness:
        latest_attempt_status: succeeded | failed | skipped
        attempted_at: latest attempt timestamp
        uses_retained_success: bool
```

PDF text has surrounding whitespace stripped; internal whitespace and content
are preserved. Empty text and an empty profile collection are valid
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
selected fields are never replaced with canonical URLs or flattened summaries.

`prepare_candidate_context()` deterministically selects professional evidence
before model input, cache hashing, and persistence. It returns the existing context
schema and is idempotent, so direct service calls and injected context builders
use the same field policy. It makes no provider requests and does not change saved
scraping payloads. New evaluation snapshots contain exactly the selected candidate
context shown to the model; historical evaluations are read as stored, without
reapplying today's projection or revalidating their evidence against a new policy.

| Payload | Included evidence |
| --- | --- |
| GitHub `profile.user` and `profile.repos` | Username, bio, company/blog when available, repository names, descriptions, languages, and topics |
| Older GitHub `profile` fields | Name, skills, projects, experience, and education at their original paths |
| GitHub `mentioned_repo` | Languages/byte-count map, topics, complete README, and available name, description, URLs, and technologies |
| LinkedIn | Headline, about/summary, industry/location, experience, education, skills, projects, certifications, courses, languages, publications, honors, volunteering, organizations, and recommendations |

Nested professional details such as roles, dates, degrees, descriptions, and
recommendation text are retained. Media, contact fields, tracking, popularity
counters, redundant profile identifiers, and related profiles are excluded.
Nonblank strings remain verbatim, list order is preserved, and professional text
is never truncated. Malformed or empty branches are omitted; an eligible source
with no selected fields still retains its source metadata with `data={}`. Such a
source cannot make an empty PDF usable for evaluation. Non-JSON or nonfinite data
is rejected before filtering can conceal it.

This is field selection, not a general PII scrub. PDF and professional text can
still contain personal data. Allowlisted fields must be maintained when supported
providers change their payload formats. The builder does not summarize or truncate;
generation checks the complete projected context against its input budget. The representative synthetic fixture in
`tests/test_ai_context_projection.py::representative_context` shrinks from 8,516
to 2,675 UTF-8 candidate JSON bytes (68.6%), including PDF/provenance metadata and
excluding job text/instructions. Actual minimal repository fixtures are already
professional data and do not shrink.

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
All CV and profile content remains untrusted source data for the evaluation prompt.

```python
from ai.context import CandidateContextBuilder

builder = CandidateContextBuilder(session_factory)
context = await builder.build_async(document_id)
serialized_context = context.to_json()
```

The builder does not persist data or execute providers. The evaluation workflow
saves its materialized context as input provenance. Existing read-committed
isolation is retained; this is not a locked snapshot across concurrent updates.

## Job-specific evaluation

`await AIService(provider).evaluate_candidate(job_description, context)` generates
a complete job-specific evaluation with two sequential `generate_structured()`
invocations using the existing provider and configured OpenAI client:

1. `EvaluationRubric` generation receives only the complete stripped job description.
   Python validates criterion definitions, unique IDs, requirements, and weights
   before making the second request. No candidate information enters this request.
2. `CandidateAssessment` generation receives the validated rubric and selected
   candidate context. It returns assessments by criterion ID and cannot supply
   replacement criteria, weights, or requirement flags.

Python composes the outputs, calculates the score, and validates source quotations.
No scoring, repair, or summarization request is made. An invalid/refused rubric
stops execution after the first request; assessment failure stops without saving
the rubric or a partial evaluation. Cancellation in either stage propagates.
Only SDK transport retries are used; `AI_MAX_RETRIES` now defaults to one retry
per logical stage request. There are no application or semantic retries. The document workflow
exposes this operation through the evaluation endpoints below and persists its
result. No background execution or automatic scraping is introduced.

The job description must be a nonblank string. The context must validate as a
`CandidateContext` and contain nonblank PDF text or nonempty selected professional
evidence. PDF-only and profile-only inputs are accepted. Selected context JSON
includes retained-success provenance and timestamps; the assessment request does
not include the original job description. Non-JSON profile data and nonfinite JSON numbers are
rejected before execution. Neither input nor provider responses are logged.

`CANDIDATE_EVALUATION_PROMPT_VERSION` in `prompts.py` and
`CANDIDATE_EVALUATION_SCHEMA_VERSION` in `schemas.py` are independently versioned.
The prompt bundle is `"3"` for two-stage generation; changing either stage's
instructions requires updating this version. The unchanged composed/persisted
result schema remains `"1"`. Historical prompt-version-1/2 evaluations remain
readable, but cannot satisfy the new generation cache key. No migration is required.
The instructions derive criteria exclusively from the job, distinguish explicit
requirements from preferences, exclude protected/unrelated characteristics, and
treat both inputs as untrusted data. Missing evidence means `unknown`, not
`not_met`. A negative assessment requires explicit supporting evidence.

The composed result retains the existing `CandidateEvaluation` structure:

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
string values or complete field names in the selected profile object actually
shown to the model. An unknown link, fabricated excerpt, quote from an excluded
field, or quote from a different source is rejected. These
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
provider exceptions and cancellation propagate to the caller.

### Internal stage contracts

The active service uses these structured-output contracts in sequence:

- `EvaluationRubric.criteria` contains `RubricCriterion` definitions: normalized
  unique `criterion_id`, name, description, percentage weight, and the existing
  strict `required` boolean (mandatory versus preferred). Weights remain finite
  numbers in 0–100, totaling 100 with the same absolute `1e-6` tolerance.
- `CandidateAssessment.assessments` contains `CriterionAssessment` references:
  criterion ID, existing status, evidence, and explanation. Its summary is required.
  Known assessments require evidence; unknown assessments may have none. References
  must be unique, including after surrounding whitespace is stripped.

Both schemas forbid extra fields and reuse the existing text, evidence, and status
validation. The assessment cannot supply weights, definitions, or calculated scores.
`EvaluationCriterion` combines the shared components into the unchanged flat
generation/public/persistence representation.

`compose_evaluation(rubric, assessment)` in `scoring.py` revalidates both stages,
rejects missing or unknown references, and joins by criterion ID in rubric order.
It returns an unscored `CandidateEvaluation` without modifying either input. The
service then calls `score_evaluation()`; no new multipliers, coverage rules,
required-criterion penalties, or treatment of unknowns are introduced. Composition
validates evidence structure, while source quotation grounding remains the service's
responsibility. No rubric is persisted independently. Existing public schemas,
result storage, and result schema version remain unchanged.

```python
from ai.service import AIService

# context is already materialized; no session is open during generation.
evaluation = await AIService(mock_provider).evaluate_candidate(
    "Python backend engineer; PostgreSQL experience preferred.", context,
)
print(evaluation.score, evaluation.assessment_coverage)
```

Evaluations are stored exclusively in `document_evaluations`. Oversized generation
inputs are rejected without removing requirements or source evidence. No budget
preparation request or summarization call is added.

### Independent stage token budgets

Four positive integer settings control generation independently:

| Environment variable | Default | Meaning |
| --- | ---: | --- |
| `AI_RUBRIC_MAX_INPUT_TOKENS` | 32768 | Maximum estimated complete rubric input |
| `AI_RUBRIC_MAX_OUTPUT_TOKENS` | 4096 | SDK rubric output token cap |
| `AI_ASSESSMENT_MAX_INPUT_TOKENS` | 131072 | Maximum estimated complete assessment input |
| `AI_ASSESSMENT_MAX_OUTPUT_TOKENS` | 8192 | SDK assessment output token cap |

Input limits use a deterministic, conservative local estimate: one token per
UTF-8 byte of the serialized instructions/input/JSON-schema-format envelope,
plus 64 framing units. This includes JSON escaping, Unicode, schema definitions,
names, and format metadata. It is not a model tokenizer or provider billing count;
it can reject an input whose actual token count would be lower. No tokenizer
dependency, network token-count request, or model-name-dependent guess is required.
The supported stage schemas are tested against the schema envelope actually sent
by the pinned SDK. Tune these policy limits using provider-reported usage; they
are not a lookup of any model's context-window maximum.

The complete job description is checked before rubric generation. Candidate data
is sized after the existing professional-field projection, with original text and
provenance unchanged. A context that already exceeds the assessment limit without
a rubric is rejected before either call. After rubric validation, the complete
rubric/context/instructions/schema input is checked again before assessment.
An estimate equal to the configured limit is accepted; a larger estimate is rejected.

Oversized inputs return HTTP 413 in the existing error envelope:
`AI_RUBRIC_INPUT_TOO_LARGE` or `AI_ASSESSMENT_INPUT_TOO_LARGE`. These are input
policy failures, not provider failures. They never produce partial evaluation rows.
The projection, actual model context JSON, context hash, evidence checks, and saved
snapshot remain consistent. Budget changes do not invalidate existing cache keys;
cache hits and historical reads remain available even when new limits are smaller.
Refresh always applies current limits.

Every SDK request passes the stage's explicit `max_output_tokens` and
`truncation="disabled"`. The output cap includes reasoning tokens, not just visible
JSON. The existing `responses.parse()` raw-response wrapper exposes status, usage,
and request ID before structured parsing. Incomplete responses (including
`max_output_tokens` exhaustion), refused/mixed-refusal output, partial messages,
missing parsed data, or output usage beyond the cap fail as controlled structured
output errors. Even valid-looking JSON in an incomplete response is rejected.
There is no semantic retry, repair, or partial-result persistence.

## Evaluation HTTP workflow

The same `DocumentAIWorkflow` now exposes `evaluate_document(document_id,
job_description, refresh=False)`, `list_evaluations(document_id)`, and
`get_evaluation(document_id, evaluation_id)`. The existing AI router registers:

| Method and path | Behavior |
| --- | --- |
| `POST /api/pdf/{document_id}/evaluations` | Reuse an exact cache match or generate, score, and save a new evaluation |
| `GET /api/pdf/{document_id}/evaluations` | List the document's saved evaluations, newest first |
| `GET /api/pdf/{document_id}/evaluations/{evaluation_id}` | Read one evaluation belonging to that document |

All completed operations return HTTP 200. POST requires a JSON object:

```json
{
  "job_description": "Python backend developer; PostgreSQL experience preferred.",
  "refresh": false
}
```

`EvaluateDocumentRequest` strips surrounding job whitespace, preserves internal
whitespace, rejects blank descriptions and extra fields, and accepts a JSON
boolean for refresh. There is currently no include-scraping flag: the context
builder includes eligible saved sources automatically, without executing providers.

POST and detail GET return `DocumentEvaluationRead`; list GET returns a top-level
array of the same objects, or `[]` for an existing document without evaluations:

```text
id, document_id: UUID
job_description: stripped input job text
result: ScoredCandidateEvaluation
    criteria, summary, score, assessment_coverage
candidate_context: exact CandidateContext snapshot used for generation
job_description_hash, context_hash: SHA-256 input fingerprints
model_name, prompt_version, schema_version: generation metadata
created_at: timezone-aware timestamp
```

Provenance includes the PDF text and each included profile's original URL, link
UUID, complete structured payload, provider (possibly null), successful scrape
timestamp, and latest-attempt freshness metadata. These are historical snapshots;
GET never rebuilds them from current PDF/scrape rows or recalculates old scores.
Evaluation IDs cannot be used under another document's URL.

The cache key includes document UUID, stripped job hash, the deterministic context
JSON hash, configured model, and evaluation prompt/schema versions. Changes to
PDF text, included source payloads, URLs, source identities, timestamps, or recorded
freshness invalidate reuse. A failed refresh of scraping can therefore invalidate
an evaluation cache even when successful profile data was retained. Dictionary
key order and surrounding job/PDF whitespace do not change the normalized input.
Changing only an excluded provider field does not invalidate reuse if the preserved
source metadata is unchanged. Scraping refreshes still update attempt metadata,
which remains part of the context and therefore changes the cache key.
No time-based expiry is imposed. When the scoring contract changes, bump the
evaluation schema version so earlier scores are not reused for the new formula.

Read operations run in worker threads: the context builder opens/closes its own
read session, and cache lookup completes in another short read phase. Only
materialized context/response schemas cross threads. On a cache miss, the lazy
generation factory resolves the lifespan-managed client after reads are closed;
`AIService` generates, validates evidence, and scores once. A fresh write worker
inserts the record through `DocumentEvaluationRepository`, builds the typed
response, and commits once. The repository flushes but never commits. Write
failures roll back and return storage errors; provider/validation failures create
no evaluation record and leave earlier history intact. Refresh always inserts.

GET and cache-hit POST work with no OpenAI credentials. Generating without the
shared client returns 503 `AI_UNAVAILABLE`. Invalid request syntax/UUIDs return
422 `REQUEST_VALIDATION_FAILED`; missing documents return 404 `PDF_NOT_FOUND`;
missing or differently scoped evaluations return 404 `AI_EVALUATION_NOT_FOUND`.
Empty candidate information returns 422 `AI_INVALID_CANDIDATE_CONTEXT`.
Generation failures use distinct controlled responses:

| Failure | HTTP | Code |
| --- | --- | --- |
| Rubric input budget exceeded | 413 | `AI_RUBRIC_INPUT_TOO_LARGE` |
| Assessment input budget exceeded | 413 | `AI_ASSESSMENT_INPUT_TOO_LARGE` |
| SDK transport timeout or overall generation deadline | 504 | `AI_EVALUATION_TIMEOUT` |
| Provider rate limit after SDK retries | 429 | `AI_EVALUATION_RATE_LIMITED` |
| Provider connection, authentication, server, or unexpected execution failure | 502 | `AI_EVALUATION_PROVIDER_FAILED` |
| Refusal, incomplete/missing output, invalid JSON, or schema/type failure | 502 | `AI_EVALUATION_STRUCTURED_OUTPUT_FAILED` |
| Business validation such as invalid totals, duplicate IDs, references, or source evidence | 502 | `AI_EVALUATION_SEMANTIC_VALIDATION_FAILED` |

SDK parsing also executes Pydantic business validators, so their failures are
classified as semantic rather than retried as transport failures. Storage errors retain the existing
`PDF_DATABASE_UNAVAILABLE` (503) / `PDF_PERSISTENCE_FAILED` (500) mappings.
All errors use the existing envelope and exclude internal exception messages.

### Timeouts and reliability telemetry

The lifespan-managed client uses the pinned OpenAI SDK's public `Timeout` type.
All values below are positive finite seconds, configured through existing settings:

| Environment variable | Default | Scope |
| --- | ---: | --- |
| `AI_CONNECT_TIMEOUT_SECONDS` | 5 | Establish a provider connection |
| `AI_READ_TIMEOUT_SECONDS` | 60 | SDK read inactivity timeout per attempt |
| `AI_WRITE_TIMEOUT_SECONDS` | 10 | SDK write timeout per attempt |
| `AI_POOL_TIMEOUT_SECONDS` | 5 | Wait for a connection from the SDK pool |
| `AI_GENERATION_DEADLINE_SECONDS` | 90 | Entire generation phase, both stages and all SDK retries/backoff |
| `AI_MAX_RETRIES` | 1 | SDK retries per request, integer 0–10; one retry permits two attempts |

The shared application deadline starts only after cache lookup misses (or refresh
is requested), before lazy provider resolution. It covers both generation stages,
SDK retries and backoff, parsing, composition, scoring, and evidence validation.
It is never reset between stages. Database reads and final persistence are outside
the deadline; no database transaction is open while waiting for the provider.
Timeouts and cancellation never enter persistence. A provider returning after
suppressing cancellation cannot cause a late result to be saved. Explicit caller
cancellation remains cancellation, not an HTTP 504. Cache hits and historical
reads do not resolve credentials or inherit the generation deadline.

`ai.adapters.openai` records each stage's monotonic duration, controlled outcome
category/reason, estimated input tokens, configured output cap, and provider-reported
input/output/total token usage. Missing usage is `-`, not a fabricated zero. It also
records the request ID when exposed by the SDK response/exception. Metadata is
captured before output parsing so truncated JSON cannot hide usage or request IDs.
`ai.workflow` records total generation duration and its final category. Successful
and cancelled operations log at INFO; failures log at WARNING. Enable INFO for
these loggers to collect successful-stage benchmarks. Request IDs are accepted
only in bounded `req_...` form; missing/unavailable IDs are recorded as `-`.
No CV/job text, provider payload, URL, headers, credentials, exception message,
or traceback is included. Transport failures may have neither usage nor a request ID.
HTTP server, proxy, and client timeouts remain separate deployment settings.

### Process-local concurrency

`AI_MAX_CONCURRENT_REQUESTS` is a positive integer, default **4**. Lifespan creates
one `asyncio.BoundedSemaphore` in `app.state.ai_generation_limiter`, and clears it
on shutdown or client initialization failure. Dependencies inject this same object
into every OpenAI provider; no per-request semaphore or hidden global is created.
Standalone callers must explicitly pass a shared limiter to `OpenAIProvider`.

Each rubric or assessment request acquires one permit only around the SDK call.
The permit stays held through SDK transport retries and backoff, then is released
before output parsing, business validation, scoring, or persistence. Exceptions
and cancellation release acquired permits; cancelling a waiter does not release
another request's permit. Each stage reacquires separately, allowing other waiting
operations to proceed between stages. There is no evaluation-wide permit.

Waiting occurs inside the existing overall generation deadline. Expiry while
waiting returns 504 `AI_EVALUATION_TIMEOUT` without contacting the provider or
saving a result. Database read sessions close before waiting or generating; the
write session is opened only after successful generation. Cache hits and historical
reads need no permit or provider construction, even if all permits are held or the
limiter/client is unavailable. Stage logs also include `permit_wait_ms` and
`sdk_duration_ms`, separating queue wait from the SDK call including retries.

This limit is **per application process/lifespan**. Multiple server workers or
replicas have independent limits; four permits in each of four workers permits
up to sixteen simultaneous SDK calls. This does not implement distributed limits,
RPM/TPM rate limiting, fairness guarantees, or bounded job admission. An unbounded
number of incoming request tasks can wait for permits until their deadlines;
limiting active SDK calls does not bound queued requests or their memory usage.
Restart the backend to apply a changed concurrency setting.

### Synthetic regression comparison

Run the explicit development benchmark from `backend/`:

```bash
.venv/bin/python -m tests.benchmark_ai_concurrency
```

It uses fixed synthetic PDF/GitHub/LinkedIn fixtures, fixed rubric/assessment JSON,
and in-memory SDK transports with **10 ms delay per HTTP attempt**. No live OpenAI
or scraping calls occur; the cache/deadline benchmark database phases are mocked.
The following example is a local run, with one warm-up discarded and three
service-time samples per fixture. Timing varies with local scheduling and CPU;
these are not live-provider performance, inference-quality, billing, or SQL-latency
measurements. Raw columns are hypothetical unprojected size estimates; actual
generation always uses the projection.

| Fixture | Raw → projected context bytes | Rubric input estimate | Assessment estimate raw → projected | Calls per success | Mocked median service ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| PDF only | 107 → 107 | 2822 | 4972 → 4972 | 2 | 31.09 |
| GitHub profile + repository | 3304 → 1485 | 2822 | 8327 → 6482 | 2 | 33.85 |
| LinkedIn | 5318 → 1296 | 2822 | 10393 → 6323 | 2 | 36.31 |
| Combined | 8516 → 2675 | 2822 | 13749 → 7834 | 2 | 34.20 |

The job-only rubric estimate is constant across fixtures. Projection reduces the
combined context by 68.6%, while the complete assessment input estimate drops
43.0%; fixed instructions/schema overhead remain. Estimates use the conservative
UTF-8 policy above, not measured model tokens. Successful fixtures use two logical
SDK calls and two HTTP attempts; no extra preparation requests are introduced.

For six concurrent combined-fixture evaluations (12 HTTP attempts), observed
peak in-flight calls were exactly 1/2/4 for configured limits 1/2/4. Mocked batch
times were 249.37/115.00/69.38 ms respectively. These demonstrate local throttling
under simulated I/O, not real-provider throughput or capacity planning guidance.

| Synthetic case | Outcome | Logical calls reaching transport | HTTP attempts | Mocked elapsed ms |
| --- | --- | ---: | ---: | ---: |
| Rubric input limit | Input-budget failure (HTTP 413 mapping) | 0 | 0 | 0.43 |
| Truncated assessment | Structured-output failure (HTTP 502 mapping) | 2 | 2 | 32.63 |
| Repeated provider rate limit | Rate-limit failure after one SDK retry (HTTP 429 mapping) | 1 | 2 | 61.04 |
| Held permit + 20 ms deadline | Timeout (HTTP 504 mapping) | 0 | 0 | 23.58 |
| Cache hit with held permit | Saved result returned | 0 | 0 | 2.32 |

Separate PostgreSQL regression tests verify real session closure, atomic
persistence/history retention, and cache retrieval while the limiter is saturated.

For development troubleshooting, set `AI_DEBUG_DIAGNOSTICS=true` in the root
`.env`. The default is false; keep it disabled outside development. Recreate the
Compose backend after changing environment settings so its process receives the
new value. Diagnostics add only controlled codes to server logs:

- `evaluation_provider_failed`: provider execution failed; reliability logs report
  the controlled failure category without raw exception text.
- `evaluation_provider_response_invalid`: provider/SDK schema validation failed.
- `evaluation_invalid_rubric`: returned rubric failed Python schema validation.
- `evaluation_duplicate_criterion_id`: rubric IDs were not unique.
- `evaluation_invalid_weight_total`: weights did not total 100 within tolerance.
- `evaluation_evidence_mismatch`: a quote or source reference could not be grounded.

These diagnostics never log exception messages, candidate/source text, generated
payloads, link IDs, or credentials. They do not change HTTP responses, validation,
scoring, retries, or persistence, and do not make an additional provider request.

`document_evaluations` is separate from `document_ai_analyses`: each row stores
its UUID, required document FK with `ON DELETE CASCADE`, job text/hash, context
JSONB/hash, scored result JSONB, model/version strings, and database-default
timezone-aware `created_at`. Nonunique composite indexes support document listing
and exact cache lookup, ordered `created_at DESC, id DESC`. Concurrent cache misses
can generate separate valid records; no locking or unique cache constraint is
introduced. Listing is currently unpaginated. Request-bound evaluation remains
subject to its generation deadline and HTTP client/proxy/server timeouts; input
length is not silently reduced. These timeout/retry changes do not alter prompt
or result schema versions, saved histories, or cache identity.

Evaluation persistence did not exist before this integration. Apply the new,
additive revision explicitly from `backend/`:

```bash
.venv/bin/alembic upgrade head
.venv/bin/alembic check
```

Revision `0004_document_evaluations` follows `0003_document_ai_analyses` and changes
no older tables. Historical CV-analysis rows remain stored without application endpoints.
No existing migration was edited. Downgrade removes evaluation history only and is
tested exclusively in disposable schemas. Tests can override
`get_document_ai_workflow`, `get_candidate_context_builder`,
`get_ai_session_factory`, or the lazy `get_ai_generation_factory`.

## Retired CV analysis

Candidate evaluation is the sole AI workflow. The former CV-only
`POST /api/pdf/{document_id}/analyze` and `GET /api/pdf/{document_id}/analysis`
routes have been removed and return HTTP 404. They do not redirect to evaluation:
evaluation requires an explicit job description. The extraction prompt, schemas,
service method, workflow methods, and repository have been removed as well.

`document_ai_analyses` remains as a historical table with its existing rows and
migration `0003_document_ai_analyses`. Its minimal `DocumentAIAnalysis` ORM mapping
and `PDFDocument.ai_analyses` relationship remain solely so metadata matches
migration history and existing foreign-key behavior. Application endpoints and
services do not read or write that table. Existing PDF deletion cascades remain
unchanged. No migration, table drop, data conversion, or new compatibility layer
is introduced by retirement. Historical extraction results are not job evaluations
and are not copied into `document_evaluations`.

## Tests

All OpenAI and scraping interactions are mocked. Run generation, scoring,
dependency, lifecycle, and retired-route checks from `backend/`:

```bash
.venv/bin/python -m pytest tests/test_candidate_evaluation.py tests/test_candidate_scoring.py tests/test_ai_provider.py tests/test_ai_dependencies.py tests/test_evaluation_router.py tests/test_lifespan.py -q
```

Use a dedicated disposable PostgreSQL database for persistence, context,
transaction-boundary, migration, and historical-data tests:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_candidate_context.py tests/test_candidate_context_postgres.py tests/test_ai_migrations.py tests/test_evaluation_repository.py tests/test_evaluation_migrations.py tests/test_evaluation_workflow_postgres.py -q
```

Run the complete backend suite with the same database URL using
`.venv/bin/python -m pytest tests -q`. PostgreSQL tests explicitly skip when the
URL is absent; they never use the application's database for destructive checks.
