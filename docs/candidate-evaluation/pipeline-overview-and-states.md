# Pipeline overview and states

What happens to an applicant between arriving and appearing on the board with a score.

Status: `Partly built`. The three steps exist as three separate requests that someone has to
make by hand, the last on `feat/ai-integration-refinement`. Running them by themselves, the
processing state, and criteria per position are `Planned`.

## The steps

```mermaid
flowchart LR
    A[Applicant arrives] --> B[Extract text<br/>and links]
    B --> C[Scrape GitHub<br/>and LinkedIn]
    C --> D[Assess against the<br/>position's criteria]
    D --> E[Score and check<br/>in Python]
    E --> F[On the board]
    P[Position created] --> Q[Model drafts criteria] --> R[Recruiter approves] --> D
```

| Step | Page | Code |
|---|---|---|
| Extract text and links | [cv-text-and-link-extraction.md](cv-text-and-link-extraction.md) | `backend/pdf` |
| Scrape profiles | [github-and-linkedin-scraping.md](github-and-linkedin-scraping.md) | `backend/scraper` |
| Criteria | [position-criteria.md](position-criteria.md) | Not built |
| Assess, score, check | [scoring-and-evidence-checks.md](scoring-and-evidence-checks.md) | `backend/ai` |
| The model | [self-hosted-language-model.md](self-hosted-language-model.md) | `backend/ai/adapters` |

## What exists today

| Request | Does | Writes |
|---|---|---|
| `POST /api/upload-pdf` | Extracts text and links | `pdf_documents`, `pdf_links` |
| `POST /api/pdf/{document_id}/scrape` | Scrapes the document's links | `scrape_results` |
| `POST /api/pdf/{document_id}/evaluations` | Evaluates against a job description sent in the request | `document_evaluations` |

Each waits until its work is done before answering. Nothing calls the next one.

## Processing state

Where the system is with an applicant. Set by the worker, shown on the card
([kanban-board.md](../customer-portal/applicants/kanban-board.md)).

| State | Means | Next |
|---|---|---|
| `queued` | Accepted, waiting for a worker | `parsing` |
| `parsing` | Extracting text and links | `scraping`, or `failed` |
| `scraping` | Fetching profiles | `evaluating`. A failed scrape does not fail the applicant |
| `evaluating` | The model is assessing; Python is checking | `done`, or `failed` |
| `done` | On the board with an evaluation | |
| `failed` | A step failed after its retries. Carries the step and a code | `queued`, when someone runs it again |

## Rules

- **Each step saves before the next one reads.** A crash loses the step in progress and
  nothing before it.
- **A step can run twice safely.** Scraping reuses saved profiles; an evaluation with the
  same input is found, not repeated.
- **A failed scrape still gets an evaluation,** from the CV alone, and the applicant says
  which profiles are missing.
- **A failure carries a code, never content.** We have to be able to see why something failed
  without reading the applicant
  ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).
- **Retried a few times, then failed.** A failed applicant stays visible until a person runs
  it again or deletes it. Nothing fails silently.
- **Processing state is not stage.** The system sets one, a person the other.
- **An applicant who arrives before the criteria are approved cannot exist:** a draft
  position refuses applicants.

## Undecided

- **How many retries, and how far apart.**
- **Order of work when many arrive at once:** first come, or spread fairly across
  organisations so one customer's thousand CVs do not hold up another's ten.
- **How long each step may take** before it is treated as failed.

## Not now

Evaluating without scraping, as a faster and cheaper mode. Sources beyond GitHub and LinkedIn.
