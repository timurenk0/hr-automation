# Backend

Use Python 3.12 (as in the Docker image). From `backend/`, install dependencies
with `python -m pip install -r requirements.txt`, then run
`python -m pytest tests -q`. Pyright is included in the requirements; run
`pyright --pythonpath .venv/bin/python .` with your environment active.

Configure `DATABASE_URL` using the repository root `.env.example` as a template.
PDF uploads use `PDFService.create_document()` to parse once, persist the
document and links in one transaction, and return their persisted UUIDs. Uploads
no longer populate temporary link storage. `GET /api/pdf-parsed` still exposes
the existing legacy in-memory store; it is not a database document listing.

LinkedIn scraping uses the optional `APIFY_TOKEN` environment variable through
the existing application settings. `ApifyActorRunner()` loads it only when a run
is requested, and raises `ApifyConfigurationError` if configuration or the token
is missing. PDF uploads and application imports do not need an Apify token.
Explicit token injection into the runner remains supported. Tokens are masked
in settings representations and are never included in configuration errors.

The Apify credential previously embedded in source must be treated as
compromised: revoke it and issue a replacement before any live use. Removing it
from the current source does not remove it from Git history. Store only the
replacement in your environment or untracked `.env`; never commit a real token.

`apify-client==2.4.0` is pinned for Python 3.12. Its async Actor call returns a dictionary
with `defaultDatasetId`; dataset fetching continues to use the existing HTTP
request. Tests mock external providers and do not run paid Actors or GitHub API
requests.

`GET /api/pdf` returns a top-level array of persisted document summaries with
`id`, `filename`, `created_at`, and `links` (each link has `id`, `platform`, and
`url`). It returns `[]` for an empty database. Extracted `content` remains on the
upload and document-detail responses and is omitted from listing queries and
responses. Documents are ordered by `created_at DESC, id DESC`; links are loaded
in batches. Listing neither parses PDFs nor calls scraping providers, and does
not read the legacy store.

Use explicit Alembic commands to initialize or update the PostgreSQL schema.
See [migration setup and existing-database adoption](migrations/README.md) for
exact commands, baseline verification, and safe stamping instructions. Existing
tables must be inspected and confirmed equivalent before stamping; application
startup does not create tables or run migrations.

Scraping-result storage is defined in `scraper/models.py` and
`scraper/repository.py`, with future API contracts in `scraper/schemas.py`.
See [scraping persistence](scraper/README.md) for the schema, atomic upsert and
retention rules, example payloads, and the provider contract. `ProviderRegistry`
classifies validated URLs and resolves the existing GitHub/LinkedIn adapters;
their `.execute(targets)` methods return outcomes identified by saved link UUIDs.
LinkedIn results match by `linkedinUrl`, never by record position.
`ScrapeDocumentService` exposes async scraping and
read-only results operations, reusing cached payloads and coordinating providers
between separate read and write sessions. Session and repository factories are
injected through `scraper/dependencies.py`. `POST /api/pdf/{document_id}/scrape`
awaits scraping and persistence; `GET` on the same path reads saved results
without provider execution or writes. Both use the existing typed response and
error contracts. See the scraping guide for request examples, dependency
overrides, cache semantics, storage errors, and operational limitations.
