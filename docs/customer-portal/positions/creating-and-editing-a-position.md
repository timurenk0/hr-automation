# Creating and editing a position

A position is a title, a job description and criteria. It opens for applicants once a
recruiter has approved the criteria.

Status: `Planned`. Today there is no position: the job description is sent with each
evaluation request.

## Who can use it

Recruiters, team managers and organisation admins. Viewers can read a position's job
description and criteria.

## Creating

| Field | Required | Notes |
|---|---|---|
| Title | Yes | "Backend Engineer". Need not be unique |
| Team | Yes | Filled in when the user has one team |
| Job description | Yes | Pasted as text. The whole advertisement is fine |
| Owner | Yes | The recruiter responsible. The creator by default |
| Reference | No | The opening's id in the company's own system, so the API can find it |

Saving creates a **draft** and starts the model drafting criteria
([position-criteria.md](../../candidate-evaluation/position-criteria.md)). The page goes to
the criteria as soon as they are ready, usually within a minute.

## From draft to open

1. The recruiter reads the drafted criteria: edits names and descriptions, changes weights,
   marks must-haves, removes or adds.
2. The weights must total 100. The page shows the total and what is left.
3. **Approve and open.** The position is `Open` and accepts applicants.

## Editing an open position

| Change | Effect |
|---|---|
| Title, owner, reference | At once. Nothing else changes |
| Job description | The model offers new draft criteria. Nothing is replaced until a recruiter approves them |
| Criteria | Approving is a new version. Applicants assessed against the old one are marked outdated, and the page offers to re-run them, all or chosen |

## Position settings

Inside the position: the fields above, who follows it, where its applicants came from, and
the actions in [closing-and-archiving.md](closing-and-archiving.md).

## Rules

- **Nobody is assessed before a person approves the criteria.** A draft refuses applicants.
- **The job description alone does not change a score.** Only approved criteria do, and old
  evaluations are kept, marked outdated, never rewritten.
- **A re-run counts nothing extra** against the plan: the applicant was already counted.
- **The position's creator and owner follow it** from the start
  ([comments-and-mentions.md](../team-collaboration/comments-and-mentions.md)).
- **Duplicate** copies the title, team, job description and current criteria into a new
  draft. No applicants, no comments.

## Undecided

- **Who may approve criteria:** any recruiter, or the team manager.
- **A job description as a file or a link,** not only pasted text.
- **Positions created by the customer's system through the API,** arriving as drafts
  ([endpoints.md](../../customer-integration-api/endpoints.md)).
- **A second approver** for criteria, for companies that want one.

## Not now

Templates for criteria across positions. Publishing the opening anywhere.
