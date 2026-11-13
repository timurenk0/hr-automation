# Plans, usage and invoicing

What a company pays for, how we count it, and what happens at the limit. No price is set; this
is the shape, so the first pilots can fill in the numbers.

Status: `Planned`.

## What we charge for

**Applicants evaluated, in tiers, agreed in the contract.** A plan includes a number of
applicants per month.

- **Our costs follow applicants, not seats.** Each is a LinkedIn scrape, about $0.004 through
  Apify, and a model run on our own machine. Two recruiters with a thousand applicants cost
  us more than ten recruiters with fifty.
- **Tiers, not a meter.** A company can budget a tier. A bill that moves with every upload
  has to be approved every month.

## A plan

Defined on the console's Plans page by an owner.

| Field | |
|---|---|
| Name | |
| Applicants per month | The limit |
| Teams, users | Caps, or unlimited |
| API | Included or not |
| Price, period | For the contract. Not shown in the portal |

An organisation has one plan, with any limit overridden per organisation where the contract
says so.

## What counts as one applicant

| | Counts |
|---|---|
| A CV accepted into a position | Once, when it is accepted |
| A refused file | No |
| The same file again in the same position | No. It is not added |
| Running an evaluation again; refreshing profiles | No |
| A re-run because criteria changed | No |
| A failed applicant | Yes, unless it failed through our fault and is never completed |
| A deleted applicant | Still counted for that period |

## Usage

On an organisation's Usage tab, and for its admins in the portal: applicants this period
against the limit, by source and by team, and the last twelve periods.

## At the limit

| At | What happens |
|---|---|
| 80% | Organisation admins are emailed. The account manager is told |
| 100% | New applicants are refused, by upload and by the API, with an error that says why. Everything already there can still be read, moved, compared and commented on |
| Any time | The account manager can raise the limit, at once, once the customer agrees |

## Invoicing

By invoice, on the contract's terms. The console shows what to invoice: organisation, plan,
period, usage. The invoice itself is made in an accounting tool.

## Rules

- **Warn before, never surprise.**
- **At the limit, adding stops and reading does not.** A recruiter in the middle of a hiring
  round is never locked out of applicants they already have.
- **No automatic move to a higher plan.** Nothing is billed that the company did not agree.
  Someone on our side is told, and calls.
- **A plan change upwards is immediate; downwards, from the next period.**
- **We store no card details and build no checkout.** Every customer has signed before
  paying.
- **Prices are not in the portal.** The contract is the source.

## Undecided

- **The prices and the tiers.** They need what pilots use and what the model costs per
  applicant ([self-hosted-language-model.md](../candidate-evaluation/self-hosted-language-model.md)).
- **Monthly limits or yearly.** Hiring comes in waves; a yearly allowance may fit better.
- **What a late payment does,** and after how long.
- **Which accounting tool.**

## Not now

Paying by card. Choosing a plan without talking to us. Charging per position or per seat. A
free plan.
