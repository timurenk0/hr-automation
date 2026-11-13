# Applicant detail page

Everything about one applicant in one position: the score and what it rests on, the profiles,
the CV, and what the team has said.

Status: `Planned`. `feat/frontend` has a mock overview with skill cards and a PDF viewer
prototype. The backend returns an evaluation, a document and its scrape results as separate
requests.

## Who can use it

Everyone in the position's team. Viewers read, comment and vote.

## The header

| | |
|---|---|
| Name, email, phone | From the CV. Editable by a recruiter when extraction got it wrong |
| Stage | A selector for recruiters; text for viewers. Reject is beside it |
| Score | With coverage: "72, assessed on 85% of the weight" |
| Must-haves | Each unmet one, by name, in a band of its own above the tabs |
| Outdated | When the criteria have changed since: "Assessed against an earlier version", with Run again |
| Source and date | Uploaded by whom, or sent by which key; when |
| Previous and next | Steps through the column the applicant is in |

## The tabs

**Evaluation**

- The summary the model wrote.
- One row per criterion, must-haves first, then by weight: name, weight, status (met,
  partial, not met, unknown), the explanation, and the evidence.
- Each piece of evidence is a quote and where it is from. Clicking it opens the CV or the
  profile at that place, highlighted.
- Earlier evaluations of this applicant are listed below, by date and criteria version, and
  can be opened.

**Profiles**

| Source | Shows |
|---|---|
| GitHub profile | Username, bio, followers, repositories with language and stars |
| GitHub repository | Languages, topics, the README |
| LinkedIn | Headline, experience, education, skills |
| Other links | Listed, marked as not read |

Each with when it was fetched, and Refresh. A failed fetch says so and keeps showing the last
good data, with its date.

**CV:** the original file, and the extracted text beside it.

**Comments and votes:** [comments-and-mentions.md](../team-collaboration/comments-and-mentions.md),
[votes.md](../team-collaboration/votes.md).

**Activity:** [activity-history.md](../team-collaboration/activity-history.md).

## What you can do

| Action | Who | What happens |
|---|---|---|
| Change the stage; reject; bring back | Recruiter and above | As on the board |
| Run the evaluation again | Recruiter and above | Against the current criteria. The old one is kept |
| Refresh profiles | Recruiter and above | Fetches again, then offers to run the evaluation again |
| Correct the name or contact details | Recruiter and above | |
| Compare with others | Everyone | [side-by-side-comparison.md](side-by-side-comparison.md) |
| Delete | Recruiter and above | Everything about the applicant, for good |

## Rules

- **The score is never shown without what it rests on.** The criteria are on the same screen.
- **An unmet must-have is above the score,** not inside it. A high score must not hide it.
- **No score is explained, not hidden:** "Two criteria could not be judged from the CV or
  the profiles", with which ones.
- **Evidence opens at its source.** A recruiter checks a quote in one click.
- **Unknown is not a failing.** The screen words it as "not found in the documents", never as
  a negative.
- **The page states that the evaluation assists a decision** and does not make one.

## Undecided

- **Hiding name, photo and contact details** until the evidence has been read.
- **Questions to ask in an interview,** drawn from the partial and unknown criteria.
- **A printable or shareable summary** for someone without a login.

## Not now

Editing an evaluation by hand. Moving an applicant to another position. Attaching files.
