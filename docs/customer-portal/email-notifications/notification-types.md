# Notification types

Every email the portal sends to a customer's users: what sets it off, who gets it, and what
it may contain.

Status: `Planned`. Nothing sends email today.

## The emails

| # | When | Goes to | By default | Can be turned off |
|---|---|---|---|---|
| 1 | You were invited | The invitee | At once | No |
| 2 | Password reset; email address changed | The user | At once | No |
| 3 | A batch you uploaded finished | The uploader | At once | Yes |
| 4 | An applicant you added failed | Whoever added it | At once | Yes |
| 5 | You were mentioned | The person mentioned | At once | Yes |
| 6 | New applicants arrived through the API | The position's followers | Daily digest | Yes |
| 7 | A comment or vote on an applicant you commented on, voted on or moved | That person | Daily digest | Yes |
| 8 | A position you follow was closed or reopened | Its followers | Daily digest | Yes |
| 9 | Criteria changed; applicants are outdated | The position's followers | Daily digest | Yes |
| 10 | Applicants will be deleted in a week | Organisation admins; the position's followers | At once | Admins: no |
| 11 | Usage reached 80% of the plan; reached the limit | Organisation admins | At once | No |
| 12 | An API key was created or revoked | Organisation admins | At once | No |
| 13 | An export is ready | Whoever asked for it | At once | No |

## What an email contains

- What happened, as a sentence.
- The position's title, and a count where there is one: "5 new applicants in Backend
  Engineer".
- For a mention: who mentioned you.
- A link to the exact page, behind the login.
- A link to change what you receive.

## The daily digest

One email a day, at 08:00 in the user's time zone, with everything in kinds 6 to 9 since the
last one, grouped by position.

## Rules

- **An email carries no applicant.** No name, no score, no quote, no comment text, no file.
  It passes through an email provider and sits in inboxes we do not control
  ([what-our-staff-can-see.md](../../security-and-privacy/what-our-staff-can-see.md)).
- **A link is never a way in.** Every link opens the login page first, apart from the
  invitation and password links, which are single use and short-lived.
- **Nobody is told about their own action.** Moving a card does not email you that a card
  moved.
- **A digest with nothing in it is not sent.**
- **In the reader's language.** English or German, from the same message files as the portal.
- **You only hear about what you can open.** Leaving a team stops its emails at once.
- **Security and account emails cannot be turned off.** Everything else can.
- **The sender is ours, the organisation's name is in the subject,** so a user in a busy
  inbox knows which system is writing.

## Undecided

- **Notifications inside the portal,** beside email.
- **Whether a position's title may appear** in an email at all. Some openings are confidential.
- **A reminder** when an applicant has sat in `New` for a long time.

## Not now

Slack and Microsoft Teams. Text messages. Any email to an applicant.
