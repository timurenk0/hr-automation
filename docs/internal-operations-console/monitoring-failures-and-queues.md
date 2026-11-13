# Monitoring failures and queues

How we know the service is working, and where it is not, without reading anything a customer
put in.

Status: `Planned`. Today the backend logs requests and, with a setting switched on,
evaluation diagnostic codes. Nothing is collected or shown.

## What is on the page

| Section | Shows |
|---|---|
| Queue | Jobs waiting and running, by kind: parse, scrape, evaluate, draft criteria, email. The age of the oldest |
| Throughput | Applicants completed per hour; time from arriving to done, typical and slowest |
| Failures | By step and code, over time; by organisation |
| The model | Reachable or not; requests running; time per evaluation; share of evaluations rejected by the checks |
| Scraping | GitHub and Apify: success rate, time, and what Apify has cost this month |
| Email | Sent, bounced, rejected |
| API | Requests and errors by code, per key |
| The application | Error rate, response times, database connections |

Each failure count opens a list: organisation, applicant id, step, code, when, how many
tries. An id, never a name.

## What we are warned about

| Warning | Because |
|---|---|
| The oldest queued job is older than a few minutes | The worker is down or overwhelmed |
| The model is unreachable | Nothing can be evaluated |
| The share of evaluations failing the evidence check jumps | The model, the prompt or the extracted text changed |
| Scraping failures jump for one provider | The provider is down, or has blocked us |
| One organisation's failures jump | Something about their CVs or criteria; tell their account manager |
| Apify's cost passes a threshold | A loop, or a customer far above their usual volume |
| Emails bounce | An address, or our sending reputation |
| A backup did not run | |

## Rules

- **Ids and codes, never content.** No filename, no quote, no job description, no error
  message that might contain one. If an exception's text could hold customer content, the
  text is dropped and the type is kept. The evaluation diagnostics already work this way.
- **Every failure has a code that says what went wrong.** "Evaluation failed" is not a code.
  "Evidence quote not found in source" is.
- **Per organisation, so one customer's problem is not averaged away,** and so their account
  manager can be told before they notice.
- **The share of evaluations rejected is the model's health.** It is the first number to look
  at after any change to the model, the prompt, extraction or scraping.
- **A warning names what to do,** or links to where that is written down.
- **What we measure about a customer is in the agreement:** numbers and codes, to run the
  service.

## Undecided

- **Which tools:** for metrics, logs and warnings.
- **Who is warned, and at what hours.**
- **A public status page** for customers.
- **How long measurements are kept.**

## Not now

Tracing a single applicant through every step with its content. Analytics on how recruiters
use the portal.
