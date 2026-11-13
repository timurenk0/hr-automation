# Endpoints

What a customer's system can call. Keys, limits and errors are in
[authentication-and-api-keys.md](authentication-and-api-keys.md).

Status: `Planned`.

## The endpoints

| Method | Path | Permission | Does |
|---|---|---|---|
| `GET` | `/v1/positions` | `ingest` | Lists positions in the key's teams |
| `GET` | `/v1/positions/{position_id}` | `ingest` | One position |
| `POST` | `/v1/positions/{position_id}/applicants` | `ingest` | Adds an applicant |
| `GET` | `/v1/applicants/{applicant_id}` | `ingest` | An applicant's processing state |
| `GET` | `/v1/applicants/{applicant_id}/evaluation` | `read` | The current evaluation |
| `GET` | `/v1/positions/{position_id}/applicants` | `read` | A position's applicants, with stage and score |
| `DELETE` | `/v1/applicants/{applicant_id}` | `ingest` | Deletes an applicant, for good |

## Positions

`GET /v1/positions?state=open&reference=ENG-2041`

| Field | |
|---|---|
| `id` | Ours |
| `reference` | The id in the customer's own system, if a recruiter entered it |
| `title`, `team`, `state` | |

A customer's system maps its openings to ours by `reference`.

## Adding an applicant

`POST /v1/positions/{position_id}/applicants`, as a multipart form.

| Field | Required | |
|---|---|---|
| `cv` | Yes | The file. PDF, at most 10 MiB |
| `external_id` | No, but send it | The application's id in the customer's system |
| `name`, `email`, `phone` | No | Used instead of what we would extract |
| `source` | No | "Careers page", "LinkedIn". Shown on the card |

Answers `202 Accepted` at once:

```json
{"id": "…", "position_id": "…", "external_id": "A-88213", "processing_state": "queued"}
```

## Reading an applicant

`GET /v1/applicants/{applicant_id}`

| Field | |
|---|---|
| `processing_state` | `queued`, `parsing`, `scraping`, `evaluating`, `done`, `failed` |
| `failure` | The step and a code, when failed |
| `stage`, `rejected` | With `read` only |

`GET /v1/applicants/{applicant_id}/evaluation`, with `read`: the score, coverage, criteria
version, and each criterion with its status, explanation and evidence.

## Rules

- **`external_id` makes a retry safe.** The same one, for the same position, returns the
  applicant that exists, with `200`, and adds nothing. A network timeout must not make two
  applicants.
- **Without `external_id`, the same file twice in one position is still one applicant,**
  recognised by its content.
- **Adding answers before processing.** The customer's system does not wait minutes for a
  response; it asks later, or is told ([webhooks.md](webhooks.md)).
- **An applicant is the same however it arrived.** Same pipeline, same board, same deletion.
- **Only an open position accepts applicants.**
- **Deleting through the API is as complete as in the portal.** It is how a customer's system
  passes on an applicant's request to be erased.
- **Lists come in pages,** with a cursor for the next one.
- **Ids are random,** never a counter. An id says nothing about how many applicants a
  company has.

## Undecided

- **Creating positions through the API.** A large company keeps its openings in another
  system; `POST /v1/positions` with a title and job description would create a draft here,
  waiting for a recruiter to approve the criteria. Without it, every opening is typed twice.
- **Changing a stage through the API,** so the customer's system and the board stay in step.
- **Sending the CV as a link** we fetch, instead of a file.
- **Other file types.**

## Not now

Comments and votes through the API. Bulk endpoints. Searching applicants.
