# 6. Renewal and offboarding

What happens after the pilot: growing, renewing, changing the plan, and leaving. Leaving is
designed, not improvised: a company that cannot get out will not come in.

Status: `Planned`.

## Rollout, after a pilot that worked

| The customer | We |
|---|---|
| Creates more teams and invites their people | Raise the plan's limits as contracted |
| Opens positions across teams | |
| Connects its own system through the API | Help their developer; watch the first applications arrive ([customer-integration-api/](../customer-integration-api/authentication-and-api-keys.md)) |
| Decides who its organisation admins are for the long run | Hand over from the account manager's weekly check-in to a quarterly one |

## Renewal

- The account manager is reminded 60 days before the contract ends, and writes to the
  customer.
- Organisation admins see the end date in the portal's usage page from 60 days out.
- Renewing changes a date. Nothing in the organisation changes.

## Changing the plan

Asked for by the customer, done by the account manager in the console, effective from the
date agreed. More applicants, more teams or more users take effect at once; fewer, at the next
period ([plans-usage-and-invoicing.md](../internal-operations-console/plans-usage-and-invoicing.md)).

## Leaving

| # | Step | Who | What happens |
|---|---|---|---|
| 1 | Notice | The customer | The contract's end date is fixed. The organisation stays `Active` until then |
| 2 | Export | An organisation admin | Everything, as files they can keep ([data-retention-and-export.md](../customer-portal/organisation-settings/data-retention-and-export.md)) |
| 3 | End | The system, on the date | The organisation becomes `Ended`: read-only, no new applicants, API keys stop working |
| 4 | Grace | | 30 days in which an admin can still log in, read and export |
| 5 | Deletion | The system | Every applicant, position, comment, key and file is deleted; then the organisation's encryption key |
| 6 | Confirmation | Us | A written confirmation that it is gone, and from when backups no longer hold it |

## Rules

- **Deleting the key is the last step.** Without it, anything that survived in a backup
  cannot be read.
- **An organisation admin can ask for deletion sooner,** at any point. It is confirmed by a
  second admin where there is one, because it cannot be undone.
- **A suspended organisation is not a deleted one.** Suspension, for non-payment or misuse,
  stops logins and the API and keeps the data; it is lifted or it ends
  ([managing-organisations.md](../internal-operations-console/managing-organisations.md)).
- **We keep what the law makes us keep and nothing else:** the contract, invoices, and the
  record that the organisation existed. No customer content.
- **Coming back is a new organisation.** There is nothing left to restore.

## Undecided

- **The grace period.** Thirty days is the proposal.
- **The export's format:** files a person can read, files another system can import, or both.
- **How long backups hold deleted data,** which decides what the confirmation can say.

## Not now

Pausing a subscription. Moving an organisation's data to another vendor for them.
