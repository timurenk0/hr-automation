# Authentication and API keys

The API a customer's own system calls, at `api.<our-domain>`, so that each application
reaches us the moment it arrives and nobody uploads anything.

Status: `Planned`. The `/api` that exists is what our own frontend calls; it has no
authentication and is not this.

## Who it is for

A company whose applications already arrive somewhere: a careers page, an applicant tracking
system. Their developer connects it once. After that:

1. A recruiter creates the position in the portal and approves its criteria.
2. Someone applies on the company's careers page.
3. The company's system sends the CV to us.
4. The applicant appears on the board, assessed. Nobody at the company did anything.

A company with no developer uses bulk upload
([adding-applicants-by-upload.md](../customer-portal/applicants/adding-applicants-by-upload.md)).

## Keys

Made by an organisation admin in the portal
([api-keys.md](../customer-portal/organisation-settings/api-keys.md)).

| | |
|---|---|
| Sent as | `Authorization: Bearer <key>` |
| Belongs to | One organisation. The key decides the organisation; nothing in the address does |
| Acts in | The teams it was given |
| Permission `ingest` | Add applicants; read their processing state; list positions |
| Permission `read` | Also read evaluations and stages |
| Stored | As a hash. Shown once, when made |

## Versions

Every address starts with `/v1`. A change that could break a client is `/v2`, and `/v1` goes
on working for a period we announce. Adding a field to a response is not a breaking change.

## Limits

- Requests per minute, per key. The response headers say the limit, what is left, and when
  it resets. Over the limit answers `429` and says when to try again.
- Applicants added through the API count towards the plan like any other
  ([plans-usage-and-invoicing.md](../internal-operations-console/plans-usage-and-invoicing.md)).

## Errors

The envelope the backend already uses:

```json
{"error": {"code": "POSITION_NOT_OPEN", "message": "This position is not accepting applicants.", "details": []}}
```

| Status | Code | When |
|---|---|---|
| 401 | `INVALID_API_KEY` | Missing, wrong or revoked |
| 403 | `PERMISSION_REQUIRED` | The key lacks `read` |
| 404 | `NOT_FOUND` | The id does not exist, or is in a team the key cannot act in |
| 409 | `POSITION_NOT_OPEN` | Draft, closed or archived |
| 413, 415, 422 | The upload codes | As in [cv-text-and-link-extraction.md](../candidate-evaluation/cv-text-and-link-extraction.md) |
| 429 | `RATE_LIMITED` | Too many requests |
| 429 | `PLAN_LIMIT_REACHED` | The plan's applicants for this period are used up |

## Rules

- **A key is never a way round a role.** It sees its teams and no others, and something in
  another team is not found, not forbidden.
- **`ingest` by default.** A key that reads evaluations reads personal data.
- **Only over `https`.**
- **A code is stable; a message is not.** Clients act on the code.
- **Nothing is ever only in an error message.** What a client needs to act on is in the code
  and the details.
- **Everything a key does is in the organisation's activity,** under the key's name.

## Undecided

- **The limits' numbers.**
- **Keys that expire.**
- **A test mode,** where a developer can send made-up CVs that are processed and never counted
  or shown to recruiters.
- **Where the developer documentation lives:** a site generated from the API's definition.

## Not now

Logging in as a user through the API. Managing users, teams or settings through it. Client
libraries.
