# What the product is

Applicant screening that companies subscribe to. A company gets its own address, its teams log
in there, and applicants for each open position are read, assessed against criteria the
company approved, and laid out on a board with the evidence behind every score.

Status: `Partly built`. Reading a CV and scraping profiles are on `main`; the evaluation is on
`feat/ai-integration-refinement`. Everything about companies, teams, positions and the board
is `Planned`.

## The three things a customer touches

| | Address | For |
|---|---|---|
| The portal | `company.<our-domain>` | Recruiters and hiring managers: positions, the board, applicants ([customer-portal/](../customer-portal/portal-map-and-permissions.md)) |
| The API | `api.<our-domain>` | The company's own system, sending each application as it arrives ([customer-integration-api/](../customer-integration-api/authentication-and-api-keys.md)) |
| Us | A named person | Demo, agreement, setup, support ([customer-onboarding/](../customer-onboarding/1-demo-request-and-sales.md)) |

Our own staff work in a separate tool at `admin.<our-domain>`
([internal-operations-console/](../internal-operations-console/console-overview-and-staff-roles.md)).

## How an applicant goes through it

1. A recruiter creates a position and approves its criteria.
2. An applicant's CV arrives: uploaded by a recruiter, or sent by the company's system.
3. The system extracts the CV's text and links, scrapes the GitHub and LinkedIn profiles it
   links to, and assesses the applicant against the criteria.
4. The applicant appears as a card on the position's board, with a score and its evidence.
5. The team comments, votes, compares, and moves the card. A person decides.

## Principles

Each of these is a promise to customers. A feature that breaks one is not built.

- **A person decides.** The product ranks and explains. It never rejects, shortlists or
  contacts an applicant by itself.
- **Every score has its evidence.** Each assessment quotes the CV or a profile, and a quote
  that is not really there throws the evaluation away.
- **The company sets the bar.** No applicant is assessed before a recruiter has approved the
  criteria, and every applicant for a position is assessed against the same ones.
- **Nobody at our company can read a customer's applicants**
  ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).
- **One company never sees another's data, and one team never sees another's.**
- **Nobody signs up alone.** Every customer has had a demo, signed an agreement, and has a
  named person on our side.

## What it is not

- Not an applicant tracking system. It does not schedule interviews, write offers or email
  applicants. Companies keep the system they have and send us CVs from it.
- Not a public job board. Applicants never see or use it.

## Undecided

- **The product's name and domain.**
- **The first market.** Germany is assumed: English and German interface, data in the EU.
