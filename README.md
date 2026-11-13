# hr-automation

> Applicant screening that companies subscribe to. FastAPI and PostgreSQL on the backend,
> React on the frontend. To run it, see [backend/README.md](backend/README.md).

A company gets its own address and its teams log in there, the way they would to a project
tracker. A recruiter opens a position, approves the criteria, and applicants arrive by upload
or through the API. The system reads each CV, collects the applicant's public GitHub and
LinkedIn data, and assesses the applicant against those criteria. The team gets a board of
applicants with the evidence behind every score, and decides.

It covers screening: from a CV arriving to "worth interviewing or not". It ranks and
explains; it never rejects anyone, and never contacts an applicant. Nobody at our company can
read a customer's applicants.

**Where it stands.** The pipeline that reads and evaluates a CV exists. Everything a company
would log in to is planned and not built: there are no accounts, positions or board yet. The
plan, page by page, is in [docs/](docs/README.md).

## Contents

- [What is inside](#what-is-inside)
- [How it works today](#how-it-works-today)
- [Where it is going](#where-it-is-going)
- [Running it](backend/README.md)
- [Reading further](#reading-further)

## What is inside

`[x]` is built, `[ ]` is planned.

### Getting CVs in

- [x] Upload one PDF CV, up to 10 MiB. Empty, password-protected and non-PDF files are refused.
- [x] Extract the text and every clickable link.
- [ ] Find addresses that are written as plain text and not linked.
- [ ] Upload a folder of CVs at once, with a result per file.
- [ ] An API, so a company's own system sends each application as it arrives.
- [ ] Extract the applicant's name and contact details.
- [ ] Keep the original PDF.
- [ ] Recognise a CV that is already in the position.
- [ ] Warn when a CV is a scan with no readable text.

### Scraping

- [x] GitHub profiles and repositories linked in the CV.
- [x] LinkedIn personal profiles, through Apify.
- [x] Saved results are reused; a refresh is asked for.
- [x] A failed scrape never loses data from an earlier success.

### Evaluation

Built on `feat/ai-integration-refinement`, not merged into `main` yet.

- [x] Weighted criteria taken from the job description; each one met, partial, not met or
      unknown.
- [x] Every assessment quotes the CV or a scraped profile, and a quote that is not there
      throws the evaluation away.
- [x] The score is calculated in Python, not by the model.
- [x] An evaluation is saved with the exact input it was made from, and never changed.
- [ ] One set of criteria per position, drafted by the model and approved by a recruiter, so
      scores compare.
- [ ] Must-haves, shown apart from the score.
- [ ] A model on our own servers instead of OpenAI.
- [ ] Extraction, scraping and evaluation run by themselves in the background when an
      applicant arrives.

### Positions and applicants

- [ ] Positions: draft, open, closed, archived.
- [ ] A board per position: applicants as cards, in stages, ranked by score. An applicants
      list with placeholder data is on `feat/frontend`.
- [ ] The applicant page: criteria, quoted evidence, profiles, the CV.
- [ ] Side-by-side comparison on the same criteria.
- [ ] Reject with a reason, and bring back.
- [ ] Delete an applicant and everything held about them.

### Working together

- [ ] Comments, mentions and votes on an applicant.
- [ ] An activity history: who did what, and when.
- [ ] Email notifications, at once or as a daily digest, carrying no applicant data.
- [ ] Interface and emails in English and German.

### Companies

- [ ] An organisation per customer at its own address, created by us after a demo and a
      signed agreement. No public sign-up.
- [ ] Teams inside an organisation, each seeing only its own positions.
- [ ] Roles: organisation admin, team manager, recruiter, viewer.
- [ ] Customer content encrypted per organisation, with no staff access to it.
- [ ] A retention period, after which applicants are deleted; export and deletion of an
      organisation's data.
- [ ] Our own console for setting up organisations, plans, support and monitoring.

## How it works today

Three steps, each saved in PostgreSQL before the next one reads it:

1. **Extract.** `backend/pdf` takes the text and links out of the uploaded PDF. The file
   itself is not kept.
2. **Scrape.** `backend/scraper` fetches GitHub directly and LinkedIn through Apify, one saved
   result per link.
3. **Evaluate.** `backend/ai`, on `feat/ai-integration-refinement`, sends the CV text, the
   scraped profiles and a job description to OpenAI in one request, then scores and checks
   the answer in Python.

Each step is its own request, made by hand, and nothing chains them. There is no login: the
API is open, and every document sits in one shared space. The frontend on `main` is an upload
form.

## Where it is going

- **One backend, a background worker and our own model server.** Not microservices
  ([services-and-background-jobs.md](docs/system-architecture/services-and-background-jobs.md)).
- **Organisations and teams first.** They are a column on every table and a check on every
  request, and cheapest to add before anything is built on top
  ([separation-between-companies-and-teams.md](docs/security-and-privacy/separation-between-companies-and-teams.md)).
- **Criteria per position,** approved by a person, replacing criteria the model invents for
  each applicant ([position-criteria.md](docs/candidate-evaluation/position-criteria.md)).
- **Customers are set up by us,** after a demo and an agreement
  ([customer-onboarding/](docs/customer-onboarding/1-demo-request-and-sales.md)).

## Reading further

Start at [docs/README.md](docs/README.md): it maps the folders and says how a page is written.

| | |
|---|---|
| [backend/README.md](backend/README.md) | running it locally, settings, and the HTTP API that exists today |
| [docs/product-overview/](docs/product-overview/what-the-product-is.md) | what the product is, who uses it, and the words we use |
| [docs/system-architecture/](docs/system-architecture/services-and-background-jobs.md) | one backend, a background worker, the model server; the tables; where it runs |
| [docs/customer-onboarding/](docs/customer-onboarding/1-demo-request-and-sales.md) | a company's path from a demo request to a team using it, and out again |
| [docs/customer-portal/](docs/customer-portal/portal-map-and-permissions.md) | every page a customer's users see: positions, the board, applicants, collaboration, email, settings |
| [docs/candidate-evaluation/](docs/candidate-evaluation/pipeline-overview-and-states.md) | reading a CV, scraping, criteria, scoring and checks, our own model |
| [docs/internal-operations-console/](docs/internal-operations-console/console-overview-and-staff-roles.md) | our own tool: managing organisations, plans, support, monitoring |
| [docs/customer-integration-api/](docs/customer-integration-api/authentication-and-api-keys.md) | the API a customer's own system calls |
| [docs/security-and-privacy/](docs/security-and-privacy/separation-between-companies-and-teams.md) | what keeps companies and teams apart, what our staff can see, data protection |
| [backend/scraper/README.md](backend/scraper/README.md) · [backend/migrations/README.md](backend/migrations/README.md) | scrape result storage and providers; migrations |
