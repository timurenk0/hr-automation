# Data model

What is stored, and what belongs to what.

Status: `Partly built`. Four tables exist. The rest is `Planned`, and the names are not final.

```text
Organisation
├── Teams
│   ├── Memberships            a user's role in a team
│   └── Positions
│       ├── Criteria versions
│       └── Applicants
│           ├── CV             text, links, the original file
│           ├── Scrape results one per link
│           ├── Evaluations    one per run
│           ├── Comments, votes
│           └── Activity
├── Users, invitations
└── API keys, webhooks
```

## What exists

| Table | Holds | On |
|---|---|---|
| `pdf_documents` | A CV's filename and extracted text | `main` |
| `pdf_links` | Each link found in a CV | `main` |
| `scrape_results` | The latest scrape outcome per link, with the profile as JSON | `main` |
| `document_evaluations` | An evaluation: the job description, the input it was made from, the result | `feat/ai-integration-refinement` |
| `document_ai_analyses` | Nothing. Left from a removed feature | `feat/ai-integration-refinement` |

## What is added

| Table | Holds |
|---|---|
| `organisations` | Name, address, language, retention period, state, plan |
| `teams` | Name, organisation |
| `users` | Name, email, password hash, language, organisation |
| `team_memberships` | User, team, role |
| `invitations` | Email, team, role, who invited, expiry |
| `positions` | Title, job description, team, state, owner |
| `criteria_versions` | A position's criteria at one approval: the list, who approved, when |
| `applicants` | Position, name, contact, source, processing state, stage, rejected, who added it |
| `comments`, `votes` | On an applicant, by a user |
| `activity_events` | Who did what to what, when. No content |
| `api_keys` | Hash, permission, teams, last used |
| `webhook_endpoints` | Address, signing secret, organisation |
| `notification_preferences` | Per user, per kind |
| `staff_users`, `leads`, `plans` | Ours: the console's own tables |

## How the existing tables change

- **`pdf_documents` becomes the applicant's CV.** It gains the applicant it belongs to, and
  the stored file's location.
- **`document_evaluations` points at a criteria version** instead of carrying the job
  description, and is found again by applicant, criteria version, input hash and model.
- **`document_ai_analyses` is dropped.**

## Rules

- **Every table of customer content carries its organisation,** even where it could be
  reached through a parent. A missing join must not be able to leak a row
  ([separation-between-companies-and-teams.md](../security-and-privacy/separation-between-companies-and-teams.md)).
- **Customer content is encrypted before it is stored;** ids, states and timestamps are not,
  so the console can count without reading
  ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).
- **Deleting goes down the tree.** An applicant takes its CV, results, evaluations, comments
  and votes with it. Its activity stays, without content.
- **An evaluation and a criteria version are never edited.** A change is a new row.
- **Migrations are the only way a table changes** ([backend/migrations/](../../backend/migrations/README.md)).

## Undecided

- **How a stage is stored** if companies are later allowed to name their own.
- **Whether activity is one table** or one per feature.
