# Services and background jobs

One backend application, a background worker running the same code, and the language model as
a service of its own. Not microservices.

Status: `Partly built`. The backend application exists and does everything inside the request.
The worker, the queue and the model server are `Planned`.

## The pieces

| Piece | What it is | Why it is its own piece |
|---|---|---|
| Portal frontend | React, served at every `company.<our-domain>` | |
| Console frontend | React, served at `admin.<our-domain>` | Staff and users never share a login page or a bundle |
| Backend application | FastAPI. Serves the portal, the console and the customer API | It is the product |
| Background worker | The same codebase started as a second process. Takes jobs from the queue | Parsing, scraping and evaluating take seconds to minutes; they must outlive a request |
| Queue | Hands jobs from the application to the worker | |
| Language model server | An open-source model behind an HTTP API, on a machine with a GPU | Different hardware, scaled on its own |
| PostgreSQL | One database | Everything is relational and checked against one organisation |
| File storage | The original CV files, encrypted | Files do not belong in the database |

## Jobs

| Job | Started by | Does |
|---|---|---|
| Parse | An applicant being added | Extracts text and links from the CV |
| Scrape | Parse finishing | Fetches the GitHub and LinkedIn profiles |
| Evaluate | Scrape finishing, or a re-run | Assesses against the position's approved criteria |
| Draft criteria | A position being created, or its job description edited | Asks the model for draft criteria |
| Send email | Events, and the daily digest | [notification-types.md](../customer-portal/email-notifications/notification-types.md) |
| Retention | A daily schedule | Deletes applicants past their date |

- **A job carries ids, never content.** The worker reads what it needs with the
  organisation's key ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).
- **A job can run twice.** Every job checks what is already done before doing it again; the
  scrape cache and the evaluation's input hash already work this way.
- **A failed job is retried a few times, then marked failed** on the applicant, with a code.

## Why one application

- **The team is small.** Separate services mean separate deployments and pipelines, with
  nobody freed up by them.
- **The data is one chain.** An applicant belongs to a position, a team and an organisation,
  and every request checks that chain. Across services that check is a network call.
- **The slow part is already separate.** The model is the only piece that needs its own
  hardware.
- **The boundaries are still moving.** A service boundary drawn now is expensive to move.

## Inside the backend

One folder per feature, each with its own router, service, repository, models and schemas, as
`backend/pdf`, `backend/scraper` and `backend/ai` are today. New features follow: organisations,
teams, positions, applicants, collaboration, notifications, customer API, console.

- **A feature reaches another through its service,** never through its tables. That is what
  lets one be lifted out later.
- **Dependencies go one way.** Applicants know positions; positions do not know applicants.

## Undecided

- **The queue:** Redis with a job library, or PostgreSQL itself to start.
- **Which model server.**
- **Live updates on the board:** the portal asking again every few seconds, or a pushed
  connection.

## Not now

Splitting scraping, the customer API or notifications into their own services. Each is a
candidate if its load or its network needs come to differ.
