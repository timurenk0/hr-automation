# GitHub and LinkedIn scraping

The second step: fetching the public profiles a CV links to, so the evaluation has more than
the CV's own claims. It is part of the service for every customer, not an option.

Status: `Built`, on `main`, in `backend/scraper`. More detail on storage and providers is in
[backend/scraper/README.md](../../backend/scraper/README.md).

## What is scraped

| Link | How | What is kept |
|---|---|---|
| A GitHub profile | Directly from GitHub | Username, bio, followers; up to ten non-empty repositories with name, description, stars, language, topics |
| A GitHub repository | Directly from GitHub | Languages, topics, the README |
| A LinkedIn personal profile (`/in/…`) | Through Apify, a paid scraping service | What Apify returns, unchanged: headline, experience, education, skills and more |
| Anything else | Not scraped | Marked `skipped` |

## How a link is judged

The address is checked strictly before anything is fetched: scheme, exact host, no
credentials, default port, the shape of the path. `github.com.evil.example` is not GitHub. An
address that passes is rewritten to one canonical form for the request; the original is what
is stored and shown.

## One result per link

`scrape_results` holds the latest outcome for each link.

| Field | |
|---|---|
| `status` | `succeeded`, `failed`, `skipped` |
| `provider` | `github`, `linkedin_apify`, or empty |
| `data` | The profile, as JSON |
| `error_code` | Why it did not succeed |
| `attempted_at`, `scraped_at` | The latest attempt; the latest success |

| Error code | Means |
|---|---|
| `UNSUPPORTED_URL` | No scraper for this address |
| `PROVIDER_UNAVAILABLE` | The provider failed, or is not configured |
| `PROVIDER_TIMEOUT` | It took too long. An Apify run may take up to five minutes |
| `INVALID_PROVIDER_RESPONSE` | The answer was not in the expected shape |
| `MISSING_PROVIDER_RESULT` | The provider answered, without this profile |
| `AMBIGUOUS_PROVIDER_RESULT` | More than one answer for one profile |

## Rules

- **A failure never erases a success.** A failed or skipped attempt updates the status and
  keeps the earlier profile and its date.
- **Saved profiles are reused.** A link with data is not fetched again unless a refresh is
  asked for. LinkedIn costs about $0.004 a profile; GitHub is free.
- **One provider failing is not an error.** Its links get `failed`; the others are unaffected,
  and the applicant is still evaluated.
- **The profile is stored whole.** Nothing is flattened into columns, so a provider adding a
  field needs no migration.
- **Only public profiles, and only ones the applicant linked to.** We never search for a
  person by name.
- **The latest outcome only.** It is not a history of attempts.

## To change

- **Run by itself** after extraction, in the worker.
- **Belong to an organisation.** The same profile in two companies' CVs is fetched and stored
  twice, never shared
  ([separation-between-companies-and-teams.md](../security-and-privacy/separation-between-companies-and-teams.md)).
- **Encrypt `data`** with the organisation's key.
- **A GitHub token,** so many applicants at once do not hit GitHub's limit for anonymous
  requests.

## Undecided

- **LinkedIn.** Whether scraping it through a third party, in a service we sell, is acceptable
  under its terms and under the law
  ([data-protection-and-gdpr.md](../security-and-privacy/data-protection-and-gdpr.md)).
- **How old a saved profile may be** before it is fetched again without being asked.
- **Trimming before the model sees it:** READMEs and most LinkedIn fields are long and rarely
  used.

## Not now

Portfolio sites, Stack Overflow, Xing, Google Scholar. Private repositories.
