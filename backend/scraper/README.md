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
to the caller; future application services can map them to controlled errors.
Only `error_code` is stored, never an exception object or traceback.

`scraper.schemas` defines the future request/result/document contracts and reuses
`core.exception_handlers.ErrorBody`. Requests accept omitted/null link IDs, reject
empty lists, validate UUIDs, and deduplicate IDs in input order. No schema queries
the database. `supported` must be provided by later URL-aware classification; it
is not inferred from platform. No scraping routes or orchestration are installed.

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
