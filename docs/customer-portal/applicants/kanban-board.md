# Kanban board

A position's applicants as cards in columns, one column per stage. The same applicants are
also a table, for positions with hundreds.

Status: `Planned`. `feat/frontend` has an applicants list with placeholder data and three
filter tabs.

## Who can use it

Everyone in the team sees it. Recruiters and above move cards.

## The columns

`New` → `Shortlisted` → `Interview` → `Offer` → `Hired`

Each column shows its name and its count. **Rejected** is not a column: it is a list of its
own, one click from the board.

## A card

| On the card | |
|---|---|
| Name | The filename until a name is found |
| Score | 0 to 100. A dash when there is none, with the reason on hover: a criterion could not be judged |
| Must-have mark | When a must-have is not met |
| Outdated mark | When the evaluation was made against older criteria |
| Processing state | Queued, parsing, scraping, evaluating: shown while it is not done. Failed: shown in red, with Run again |
| Votes | Yes and no counts |
| Comments | A count; highlighted when one mentions the viewer |
| Source | Uploaded, or sent by the company's system |
| Added | How long ago |

Clicking a card opens the applicant
([applicant-detail-page.md](applicant-detail-page.md)).

## What you can do

| Action | Who | What happens |
|---|---|---|
| Drag a card to another column | Recruiter and above | The stage changes. Recorded in the applicant's activity |
| Reject | Recruiter and above | From the card's menu, with an optional reason. The card leaves the board |
| Bring back | Recruiter and above | From the Rejected list, into the stage it left |
| Select cards | Everyone | Then Compare, for two to four ([side-by-side-comparison.md](side-by-side-comparison.md)) |
| Filter | Everyone | Unmet must-have; has no score; outdated; failed; source; has comments; mentions me |
| Search | Everyone | By name |
| Add applicants | Recruiter and above | [adding-applicants-by-upload.md](adding-applicants-by-upload.md) |

## The table

The same applicants as rows, with the card's fields as columns and one column per criterion
showing met, partial, not met or unknown. Sortable by any column.

Rows can be selected for an action on many at once: move to a stage, reject, run the
evaluation again, delete.

## Rules

- **Dragging a card changes its stage and nothing else.** No email to the applicant, no
  evaluation, no deletion. A recruiter must never wonder what a drag will set off.
- **Within a column, highest score first.** No score sorts last: a missing number is not a
  zero.
- **The system never moves a card.** New applicants arrive in `New` and stay until a person
  moves them.
- **Rejected is off the board** so the board shows who is still in play. Nothing is lost, and
  it can be undone.
- **A failed applicant stays visible** in `New`, marked, until it is run again or deleted.
- **The board updates by itself** as applicants are processed and colleagues move cards.
- **A closed position's board is read-only.**

## Undecided

- **Stages a company names itself.** Five fixed ones to begin with. Per organisation or per
  team, when it comes.
- **Order within a column:** by score always, or draggable by hand.
- **A limit on a column,** as some boards have.
- **How it updates:** asking again every few seconds, or pushed.

## Not now

Swimlanes. Automations ("when moved to Interview, do X"). A board across several positions.
