# Closing and archiving

What happens to a position when the hiring is over, and the difference between closing,
archiving and deleting.

Status: `Planned`.

## The states

```text
Draft ──approve criteria──> Open ──close──> Closed ──archive──> Archived
                              ^               │                    │
                              └────reopen─────┘ <────restore───────┘
```

| State | New applicants | Cards can be moved | In the position list | Retention clock |
|---|---|---|---|---|
| Draft | No | | Yes | |
| Open | Yes | Yes | Yes | Only for rejected applicants |
| Closed | No | No. Read-only, except comments | Yes | Running |
| Archived | No | No | Only under the Archived filter | Running |

## What you can do

| Action | Who | What happens |
|---|---|---|
| Close | Recruiter and above | Asks for a reason: filled, cancelled, on hold. The API refuses new applicants for it. Followers are told. The retention clock starts |
| Reopen | Recruiter and above | Open again. The clock stops for applicants not rejected |
| Archive | Recruiter and above | Only a closed position. It leaves the list |
| Restore | Recruiter and above | Back to Closed, in the list |
| Delete | Team manager, organisation admin | The position and every applicant in it, at once and for good |

## Rules

- **Closing is the end of hiring; archiving is tidying.** Neither deletes anything.
- **Closing starts the clock.** Applicants are deleted a set time later
  ([data-retention-and-export.md](../organisation-settings/data-retention-and-export.md)).
  Archiving does not stop it, and does not hide the position from it.
- **A closed position can still be read and commented on.** The decision is often written up
  after it is made.
- **Applicants in progress finish.** A CV that arrived a second before closing is still
  parsed and evaluated.
- **An archived position's applicants are still found by a deletion request.** Out of sight
  for recruiters is not out of reach for the law.
- **Delete says what it will remove:** the number of applicants, comments and files, and asks
  for the position's title to be typed.
- **When retention empties a closed position,** the position stays, with its title, criteria,
  dates and counts, and no applicants. A company can still see that it hired for it.

## Undecided

- **Archiving automatically** some time after closing.
- **Whether "on hold" is a state of its own:** not accepting applicants, clock not running.

## Not now

Archiving a single applicant. Merging two positions.
