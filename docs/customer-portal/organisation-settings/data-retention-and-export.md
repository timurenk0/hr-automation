# Data retention and export

How long applicants are kept, how a company gets its data out, and how it deletes it.

Status: `Planned`. Today nothing is ever deleted, and no endpoint deletes anything.

## Who can use it

Organisation admins only.

## What is on the page

Organisation → Data.

| Section | Shows |
|---|---|
| Retention | The period, and how many applicants will be deleted in the next 30 days |
| Export | A button, and past exports with who asked and when |
| Delete the organisation | A button, behind two confirmations |

## Retention

- **An applicant is deleted a set time after their position closes.** The organisation admin
  chooses the time, up to a maximum we set.
- **Rejected applicants of an open position are deleted on the same clock,** counted from the
  day they were rejected. An opening that stays open for a year must not keep everyone who
  was turned down in its first week.
- **Hired applicants follow the same rule.** Their employment record lives in the company's
  own systems, not here.
- **Reopening a position stops the clock** for the applicants still in it.
- **A warning goes out a week before,** to organisation admins and the position's followers
  ([notification-types.md](../email-notifications/notification-types.md)).
- **Shortening the period applies to everyone already stored.** The page says how many will
  be deleted at once, before the admin confirms.

## Export

| | |
|---|---|
| What | Positions, criteria, applicants with their CVs, profiles, evaluations, comments, votes, activity. All teams, or chosen ones |
| How | Asked for on the page; prepared in the background; the admin is emailed when it is ready and downloads it from the page after logging in |
| For how long | The download is there for seven days, then deleted |

- **The email has no link to the file.** It says the export is ready; the file is behind a
  login.
- **Every export is in the organisation's activity:** who, when, which teams.

## Deleting

| What | Who | Removes |
|---|---|---|
| One applicant | Recruiter and above | The CV and its file, links, profiles, evaluations, comments, votes |
| One position | Team manager, organisation admin | The position, its criteria, all its applicants |
| The organisation | Organisation admin | Everything, then its encryption key ([6-renewal-and-offboarding.md](../../customer-onboarding/6-renewal-and-offboarding.md)) |

- **Deletion cannot be undone,** and the confirmation says so, with the count of what goes.
- **What remains is a line in the activity:** an applicant was deleted, by whom, when. No
  name, no content.
- **An applicant who asks the company to delete their data** is answered by deleting the
  applicant. Finding them is a search by name or email within the admin's reach.

## Undecided

- **The default period and the maximum.** Six months after a position closes is common in
  Germany; it needs checking.
- **Keeping an applicant longer with their consent,** for a future opening.
- **The export's format.**

## Not now

A different retention period per team or per position. Automatic export on a schedule.
