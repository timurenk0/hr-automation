# Scraping result persistence

`ScrapeResult` stores one latest outcome per saved PDF link. `link_id` is the UUID
primary key and a foreign key to `pdf_links.id` with `ON DELETE CASCADE`. Deleting
a document cascades through its links to their results. A link with no result row
is represented as `not_scraped` only in the public schema; uploads never create
placeholder outcomes.

| Column | Type | Nullability/default |
| --- | --- | --- |
| link_id | UUID | Primary key, required, no generated default |
| provider | VARCHAR(50) | Nullable |
| status | VARCHAR(20) | Required; CHECK succeeded/failed/skipped |
| data | JSONB | Nullable |
| error_code | VARCHAR(100) | Nullable |
| attempted_at | TIMESTAMP WITH TIME ZONE | Required; server default now() |
| scraped_at | TIMESTAMP WITH TIME ZONE | Nullable |

There are no extra indexes or duplicated URL/platform/support columns. The JSON
type has a SQLite variant so existing PDF unit tests can still create shared
metadata there. PostgreSQL always uses real JSONB; database-specific scraping
tests run on PostgreSQL, including SQL NULL behavior for absent payloads.

`ScrapeResultRepository(session)` uses the injected synchronous session:

- `get_by_link_id(link_id)` returns a result or `None`.
- `get_by_link_ids(link_ids)` returns existing results in UUID order with one
  query; an empty input returns `[]` without a query. Missing results are omitted.
- `upsert_result(link_id, *, provider, status, data=None, error_code=None,
  attempted_at=None)` uses PostgreSQL `INSERT ... ON CONFLICT DO UPDATE RETURNING`.
  Repeated attempts update the same primary key, including when concurrent
  callers initially find no result. It refreshes an already-loaded ORM instance.

| Outcome | Payload and successful timestamp | Other fields |
| --- | --- | --- |
| succeeded | Replace data; set scraped_at to attempted_at | Set provider/status/attempted_at; clear error_code |
| failed | Retain successful data and scraped_at, or SQL NULL if never succeeded | Set provider/status/attempted_at/error_code |
| skipped | Same retention as failed | Set provider/status/attempted_at; optional skip code and nullable provider |

Success requires an object payload and a provider; failure requires a controlled
error code. Data supplied for failed/skipped attempts is ignored. Successful
payloads are replaced as complete objects, not merged or flattened. Attempts use
the current UTC application clock unless an aware timestamp is explicitly
provided; explicit timestamps are normalized to UTC. Naive timestamps and
`not_scraped` upserts are rejected before database access.

The latest serialized database write determines status, provider, error code,
and attempted_at. This is not an attempt-history table or an ordering mechanism
for future background tasks. A concurrent failed write cannot erase a successful
payload. Caller-supplied timestamps do not override the database write order.

The repository never commits, rolls back, or creates sessions. The caller must
commit successful operations and roll back failures. SQLAlchemy errors propagate
to the caller; the document service maps them to existing controlled storage errors.
Only `error_code` is stored, never an exception object or traceback.

`scraper.schemas` defines the future request/result/document contracts and reuses
`core.exception_handlers.ErrorBody`. Requests accept omitted/null link IDs, reject
empty lists, validate UUIDs, and deduplicate IDs in input order. No schema queries
the database. `supported` must be provided by later URL-aware classification; it
is not inferred from platform. Scraping routes use these schemas without
returning ORM instances.

Example direct LinkedIn payload in `data`, with provider `linkedin_apify`:

```json
{"firstName":"Alice","lastName":"Example","experience":[{"companyName":"Example Ltd","position":"Engineer","startDate":{"year":2023,"month":4}}],"skills":[{"name":"Python"}]}
```

Existing GitHub profile and repository payload shapes remain unchanged:

```json
{"profile":{"user":{"username":"alice","bio":"Developer","followers":12},"repos":[{"name":"project","description":"Example","stars":3,"language":"Python","topics":["api"]}]}}
```

```json
{"mentioned_repo":{"languages":{"Python":1234},"topics":["api"],"readme":"# Project"}}
```

Revision `0002_scrape_results` follows `0001_pdf_baseline`. From `backend/`, run
`.venv/bin/alembic upgrade head`, then `.venv/bin/alembic check`. See the
[migration guide](../migrations/README.md) for existing-database adoption and
PostgreSQL verification commands. No provider calls are needed to test persistence.

## Provider integration

`ScrapeTarget(link_id, url)` and `ProviderOutcome` in `scraper.scraper` form the
application-facing contract. `ScrapeProvider.execute(targets)` is asynchronous and
returns one source-identified outcome per target, with provider `github` or
`linkedin_apify`, status `succeeded`/`failed`, an unmodified payload dictionary on
success, or a controlled error code on failure. It needs no database session,
repository, FastAPI application, or HTTP request object.

Construct `ProviderRegistry()` explicitly, or inject `github=` and
`linkedin_apify=` test adapters. `classify(url)` returns a `URLClassification` or
`None`; `resolve(classification)` returns the matching adapter or `None`. The
registry has no execution fallback, global instance, or plugin discovery.
Revalidate targets inside each adapter even after registry resolution.

Classification accepts GitHub profiles/repositories and LinkedIn `/in/` profiles
only. It validates scheme, exact host allowlists, credentials, default ports,
path segments, resource-name syntax, and known reserved GitHub routes. Hostname
casing, HTTP/HTTPS, optional `www`, default ports, trailing slashes, query
parameters, and fragments canonicalize to an HTTPS resource URL. Encoded path
segments are decoded once and validated, preventing encoded separators and dot
traversal. Canonicalization is for provider requests only: persisted URLs and
short platform identifiers are unchanged. Stored platform labels are never used
for provider selection. No redirects are followed by the clients.

`GithubScraper.execute()` validates each target and calls its existing
`scrape([canonical_url])` method separately, retaining the existing sequential
request behavior. The original profile/repository API requests and payloads are
preserved. A failed target produces its own outcome and does not abort the rest.

`HarvestApiLinkedInScraper.execute()` deduplicates canonical profile queries while
retaining every requested link ID. It uses the same Actor and input mode as
before. Results are indexed only by the validated top-level `linkedinUrl` field,
which is part of the [Actor's documented output](https://apify.com/harvestapi/linkedin-profile-scraper).
LinkedIn profile identifiers are case-insensitive, as described in
[LinkedIn's public URL guidance](https://www.linkedin.com/help/linkedin/answer/a542685/manage-your-public-profile-url).
The full returned dictionary remains the payload; nested experience, education,
skills, summary, and other fields are not projected or normalized.

Output ordering is irrelevant. Missing profiles receive `MISSING_PROVIDER_RESULT`;
malformed or missing identities never get assigned by position. Well-identified
profiles can still succeed in a partially malformed batch. Unrelated profiles
are ignored. Identical duplicate records coalesce; conflicting records for the
same identity produce `AMBIGUOUS_PROVIDER_RESULT` for all requested links with
that identity. Distinct persisted links pointing to the same profile each receive
an outcome with their own link ID. Identified error records are failures rather
than successful profile data. Redirected/renamed identities are not guessed.

`ApifyActorRunner` now uses `ApifyClientAsync` from the unchanged declared and
installed `apify-client==2.4.0`. Actor calls return a dictionary containing
`defaultDatasetId`; see the [versioned SDK implementation](https://github.com/apify/apify-client-python/blob/v2.4.0/src/apify_client/clients/resource_clients/actor.py).
Only successful Actor runs proceed to dataset retrieval. The existing async HTTP
dataset request remains in place, with a validated dataset ID, a 30-second HTTP
timeout, and redirects disabled. Actor runtime/wait limits are 300 seconds, with
a 330-second outer wait limit and no SDK retries. Cancellation propagates.
Settings and the masked token are loaded on execution, not import/construction;
the optional explicit-token constructor remains supported. Actor log streaming
is disabled. Empty/invalid credentials become a controlled provider failure.

Provider codes use the existing uppercase identifier convention:

- `MISSING_CREDENTIALS`
- `PROVIDER_TIMEOUT`
- `PROVIDER_UNAVAILABLE`
- `RESOURCE_NOT_FOUND`
- `INVALID_PROVIDER_RESPONSE`
- `MISSING_PROVIDER_RESULT`
- `AMBIGUOUS_PROVIDER_RESULT`
- `UNSUPPORTED_URL`

Outcomes do not contain exception objects or API `ErrorBody` values. Unexpected
errors produce safe diagnostics containing the exception class and function/line
frames, without messages, locals, source lines, request payloads, or secrets.
Converting codes to response messages remains an application-layer concern.

`ScrapeProvider.execute(targets)` is the application-facing interface. The unused
`Scraper` protocol and the old `retrieval/` prototype have been removed. The
adapters' `.scrape(urls)` methods remain part of the active implementation:
both adapters call them from `.execute(targets)`. `ScrapeDocumentService`
coordinates persisted links, caching, provider batches, transaction ownership,
and response mapping as described below.

All provider interactions in these tests are mocked:

```bash
.venv/bin/python -m pytest tests/test_provider_registry.py tests/test_github_provider.py tests/test_linkedin_provider.py tests/test_apify_provider_runner.py tests/test_provider_isolation.py tests/test_scraper_configuration.py -q
```

## Document orchestration

`ScrapeDocumentService` exposes two asynchronous application operations:

```python
await service.scrape_document(document_id, link_ids=None, refresh=False)
await service.get_document_results(document_id)
```

Both return `ScrapeDocumentResponse`, with detached typed result objects. Public
URLs and platform strings come from the saved PDF links. Provider identifiers
come from registry classification and are saved separately in scraping rows.
The service has no FastAPI request/response objects or route dependencies.

Construct it with a session factory and registry. The factory must return a
fresh synchronous SQLAlchemy session each time. The HTTP dependencies use the
existing cached engine and sessionmaker; non-HTTP callers can construct it directly:

```python
from core.database import SessionLocal, get_engine
from scraper.provider_registry import ProviderRegistry
from scraper.service import ScrapeDocumentService

service = ScrapeDocumentService(
    session_factory=lambda: SessionLocal(bind=get_engine()),
    registry=ProviderRegistry(),
)
```

No engine is created by the service. Its optional `pdf_repository_factory` and
`result_repository_factory` constructor arguments allow tests to substitute
repositories while retaining the same session lifecycle.

The operation has three phases:

1. **Read:** open a session, verify the document, load deterministically ordered
   links, validate the complete selection, batch-load saved results, and build
   detached metadata/payload snapshots. Close the session and its read transaction.
2. **Execute:** group uncached supported targets by provider and execute groups
   sequentially, with one adapter call per group. No database session or
   transaction remains open while awaiting providers. Providers receive only
   `ScrapeTarget` objects, never repositories or sessions.
3. **Persist:** open a new session, upsert every changed result through the
   existing repository, build typed results from the returned database values,
   and commit once. Any failure rolls the transaction back and raises a storage
   error. A response is returned only after commit succeeds.

Cache-only operations and read-only retrieval do not open a write session or
commit. A write failure never becomes a provider outcome. Existing
`PDFPersistenceError`/`PDFDatabaseUnavailableError` and their database-error
classification are reused for this PDF-document operation. Missing documents use
`PDFNotFoundError`; invalid selections use `InvalidLinkSelectionError` (422).

The complete read and persistence phases run in AnyIO worker threads. Each phase
creates, uses, and closes its session in the same worker; providers still run on
the event loop without an open database session. AnyIO cancel scopes wait for an
active worker phase to finish. Direct asyncio task cancellation can stop waiting
earlier, but cannot interrupt SQL or guarantee that a write will not commit;
session cleanup and transaction completion remain owned by the worker.

Omitted/null IDs select all links in repository order (`platform`, then UUID).
Explicit IDs are deduplicated in request order. Empty lists, unknown IDs, or IDs
belonging to another document reject the whole operation before any provider or
write runs. Empty documents return an empty result list.

A supported link's cache is reusable when `data is not None` and `scraped_at is
not None`, including `{}` and retained data after a failed or skipped attempt.
The saved latest status, error, and timestamps are returned unchanged; reusing
an older successful payload does not mark the latest attempt successful. Rows
without a valid successful payload/timestamp are retried. Refresh forces execution
of every selected supported link. Failed refreshes retain the database's last
successful payload and timestamp through the repository's atomic upsert.

Unsupported POST targets are recorded as `skipped` with `UNSUPPORTED_URL` and a
null provider, preserving prior successful data. Read-only retrieval never writes
skips: it reports current URL support and the saved state, or `not_scraped` with
null payload/error/timestamps when no row exists. It never calls providers.

Provider outcomes are accepted only for planned UUIDs and the correct provider.
They are never associated by list position. Missing, malformed, or duplicate
outcomes become controlled per-link failures; duplicate outcome UUIDs are
ambiguous even when repeated records appear identical. Unexpected UUIDs are
ignored. Successful data must be a JSON-serializable object, and failed outcomes
must contain a known controlled code with no failed payload. Other links can
still succeed if one link or provider group fails. Cancellation propagates.

`scraper.error_mapping.stored_error_body()` maps known codes to the existing
`ErrorBody` schema with fixed messages and empty details. Legacy `TIMEOUT` and
`RATE_LIMITED` codes remain readable. Unknown stored codes become a generic
controlled error; raw unknown strings are never echoed as response messages or
codes. Existing provider diagnostics avoid exception messages and secrets.

Concurrent requests can both observe an uncached link and execute a provider.
There are no cross-phase locks or in-flight request coalescing. Atomic upserts
retain one row per link; the latest serialized database write determines the
latest attempt, and failed writes preserve successful data already in the
database. Cache hits are not rewritten and reflect the read-phase snapshot,
which can become stale before the response. Deleting a document during provider
work can cause a foreign-key storage failure; the entire write phase rolls back.
Further concurrency hardening is deferred rather than adding queues or locks.

Focused tests use mocked providers and the existing disposable PostgreSQL fixture:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_scrape_document_service.py tests/test_scrape_document_service_postgres.py -q
```

## HTTP API

The existing FastAPI app registers the scraping router once under `/api`, with
the `Scraping` tag and these operations:

| Method and path | Operation ID | Behavior |
| --- | --- | --- |
| `POST /api/pdf/{document_id}/scrape` | `scrape_pdf_document` | Await scraping and persistence for selected links |
| `GET /api/pdf/{document_id}/scrape` | `get_pdf_scrape_results` | Read every link's saved result without executing providers or writing rows |

POST requires a JSON object with `link_ids` set to the exact literal `"all"` or a
nonempty array of UUIDs. Use `{"link_ids": "all"}` to select all document links;
`refresh` defaults to false.

Scrape all links, reusing cached successful payloads:

```json
{
  "link_ids": "all",
  "refresh": false
}
```

Scrape selected links and force refresh:

```json
{
  "link_ids": ["4a439a69-278f-4a3c-9a8e-46819c0fd106"],
  "refresh": true
}
```

Replace the illustrative UUID with a persisted `links[].id` from
`GET /api/pdf/{document_id}`. The document UUID belongs in the URL, not in the
request body. To refresh all supported links, send
`{"link_ids": "all", "refresh": true}`. OpenAPI `/docs` includes selectable
examples for all links, selected links, and refreshing all links.

Pydantic rejects omitted/null selections, empty ID lists, other strings,
non-UUID array elements, and unknown fields with HTTP 422. `refresh` accepts only
JSON booleans, not strings or numbers. Duplicate UUIDs are deduplicated in request
order. The previous `{}` and `{"link_ids": null}` all-links bodies are no longer
accepted. The route maps explicit `"all"` to the service's existing internal
all-links selection; service callers and GET behavior are unchanged.

These bodies return HTTP 422 with `REQUEST_VALIDATION_FAILED`:

| Invalid request body | Reason |
| --- | --- |
| `{}` | `link_ids` is required |
| `{"link_ids": null}` | Null cannot select all links |
| `{"link_ids": []}` | Selected UUID arrays must be nonempty |
| `{"link_ids": "ALL"}` | Only the exact lowercase literal `"all"` is accepted |
| `{"link_ids": ["all"]}` | Array elements must be UUIDs |
| `{"link_ids": "all", "refresh": "true"}` | Refresh must be a JSON boolean |
| `{"link_ids": "all", "refresh": 1}` | Numbers are not boolean refresh values |
| `{"link_ids": "all", "force": true}` | Unknown fields are forbidden |

Malformed UUIDs and arrays mixing valid UUIDs with invalid values also return
422. A syntactically valid UUID that is unknown or belongs to another document
returns 422 `INVALID_LINK_SELECTION`. Invalid requests perform no provider calls
or writes, including when refresh is requested.

The service validates document ownership and
unknown IDs before any provider call or write. POST returns only selected links;
GET returns all links in deterministic repository order. Both return
`ScrapeDocumentResponse`, including arbitrary nested provider payloads:

```json
{
  "document_id": "05c4947e-4fe1-426e-96bf-826781009881",
  "results": [{
    "link_id": "4a439a69-278f-4a3c-9a8e-46819c0fd106",
    "url": "https://github.com/example",
    "platform": "github",
    "supported": true,
    "status": "failed",
    "data": {"profile": {"user": {"username": "example"}, "repos": []}},
    "error": {
      "code": "PROVIDER_TIMEOUT",
      "message": "The scraping provider timed out.",
      "details": []
    },
    "attempted_at": "2026-10-30T15:00:00Z",
    "scraped_at": "2026-10-29T15:00:00Z"
  }]
}
```

The failed status above is the latest attempt; the data and successful timestamp
are retained from an earlier success. UUIDs serialize as strings; timezone-aware
UTC timestamps use the existing Pydantic ISO format. Empty documents return
`{"document_id": "...", "results": []}`. Never-scraped links have `not_scraped`
and null data/error/timestamps. No result row is created by GET.

The global application exception handlers remain unchanged:

| Condition | HTTP status and code |
| --- | --- |
| Completed operation, including mixed provider failures/skips | 200 |
| Missing document | 404 `PDF_NOT_FOUND` |
| Invalid UUID, malformed/missing body, or empty ID list | 422 `REQUEST_VALIDATION_FAILED` |
| Unknown selected ID or a link belonging to another document | 422 `INVALID_LINK_SELECTION` |
| Persistence failure | 500 `PDF_PERSISTENCE_FAILED` |
| Database unavailable | 503 `PDF_DATABASE_UNAVAILABLE` |
| Unexpected application or response-serialization error | 500 `INTERNAL_ERROR` |

API errors use `{"error": {"code": "...", "message": "...", "details": []}}`.
This repository's existing `details` contract is an array, not null; request
validation returns safe location/message entries. No submitted values, SQL,
credentials, or exception messages are echoed. Result-level provider errors use
the same `ErrorBody` shape and do not turn completed operations into HTTP 500.

`scraper.dependencies` exposes separately overridable constructors for the
session factory, GitHub adapter, Apify runner, LinkedIn adapter, registry, and
service. The session factory is lazy: construction opens no session and loads no
engine/configuration. Each invocation uses `SessionLocal(bind=get_engine())`;
the existing engine is cached, and each service database phase gets a fresh
session. Repositories are constructed by the existing service inside those
sessions. Scraping dependencies do not depend on request-scoped `get_db`.
Provider clients are not executed during dependency construction, and Apify
settings/token loading remains deferred until an actual LinkedIn attempt. A
missing token produces a persisted `MISSING_CREDENTIALS` link failure; GitHub,
PDF routes, health checks, and app imports remain available.

Tests can override the entire service:

```python
app.dependency_overrides[get_scrape_document_service] = lambda: mock_service
```

Or keep the real service and repositories while overriding its infrastructure:

```python
app.dependency_overrides[get_scrape_session_factory] = lambda: test_session_factory
app.dependency_overrides[get_github_scraper] = lambda: mock_github
app.dependency_overrides[get_linkedin_scraper] = lambda: mock_linkedin
```

`get_provider_registry` and `get_apify_actor_runner` are also override points.
Restore overrides after each test. API integration tests use the existing
disposable PostgreSQL fixture; GitHub and Apify interactions are mocked.

POST is request-bound and returns HTTP 200 only after the service completes.
It creates no background task, job ID, HTTP 202 response, automatic retry, or
additional polling endpoint. Long scrapes remain subject to HTTP server, proxy,
and client timeouts in addition to existing provider timeouts. A timed-out or
disconnected client cannot assume that remote work or a database commit did not
occur. No route-level retries are added; concurrent-request limitations described
above still apply. PDF upload, listing (`GET /api/pdf`), and detail routes remain
available. The old `/api/pdf-parsed` endpoint and its in-memory storage have been
removed.

Run the targeted API/dependency tests and PostgreSQL integration tests with:

```bash
PDF_TEST_DATABASE_URL='postgresql+psycopg://test-user:test-password@localhost:5432/test-db' \
  .venv/bin/python -m pytest tests/test_scrape_router.py tests/test_scrape_dependencies.py tests/test_scrape_router_postgres.py -q
```
