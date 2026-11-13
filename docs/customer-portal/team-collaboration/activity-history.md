# Activity history

Who did what, and when: on an applicant, on a position, and across the organisation. It is
how a team catches up, and what a company shows when it is asked how a decision was made.

Status: `Planned`.

## Where it is shown

| Where | Shows | Who sees it |
|---|---|---|
| An applicant's Activity tab | Everything that happened to that applicant | The position's team |
| A position's settings | Changes to the position itself | The position's team |
| Organisation → Activity | Changes to the organisation, and everything our staff did | Organisation admins |

## What is recorded

**On an applicant**

| Event | Carries |
|---|---|
| Added | By whom, or by which API key |
| Processed | Parsed, scraped, evaluated; or failed, at which step, with which code |
| Evaluation run again; profiles refreshed | By whom |
| Stage changed; rejected; brought back | By whom, from and to, the reason if given |
| Commented; comment edited or deleted | By whom. Not the text |
| Voted; vote changed or withdrawn | By whom |
| Name or contact details corrected | By whom. Not the values |

**On a position:** created, criteria approved (which version, by whom), job description
edited, closed, reopened, archived, restored, moved to another team, an applicant deleted.

**On the organisation:** users invited, deactivated, removed; roles changed; teams created,
renamed, deleted; API keys created, changed, revoked; retention changed; exports.

## What you can do

Read it, newest first. Filter by kind of event and by person. Organisation admins can export
the organisation's activity.

## Rules

- **Nobody can edit or delete an entry,** not an organisation admin, not us.
- **An entry says who and what, never the content.** "Commented", not the comment. The
  history has to survive the applicant's deletion without holding anything of theirs.
- **Deleting an applicant leaves one entry on the position:** an applicant was deleted, by
  whom, when. No name.
- **What the system did is recorded as the system,** what an API key did as that key, and
  what our staff did as a named staff member.
- **The same record serves three readers:** the team, the company's auditor, and the customer
  checking on us. There is one history, not three.
- **It is kept as long as the organisation exists.**

## Undecided

- **Recording who opened an applicant,** not only who changed one. More complete, and much
  larger.
- **How long entries are kept** in an organisation that runs for years.

## Not now

A feed of everything on the home page. Undoing an action from its entry.
