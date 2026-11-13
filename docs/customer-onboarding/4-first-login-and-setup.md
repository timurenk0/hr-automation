# 4. First login and setup

What the customer's people see the first time: the first admin setting the organisation up,
and everyone else accepting an invitation.

Status: `Planned`.

## The first admin

1. **Opens the invitation link.** Sets a password and their language. Their name is filled in
   and can be corrected.
2. **Lands on the setup checklist,** on an otherwise empty portal.

| # | Checklist item | Leads to | Can be skipped |
|---|---|---|---|
| 1 | Confirm your organisation's details | Name, default language | No |
| 2 | Decide how long applicants are kept | [data-retention-and-export.md](../customer-portal/organisation-settings/data-retention-and-export.md) | No |
| 3 | Set up your teams | [teams.md](../customer-portal/organisation-settings/teams.md). One exists already | Yes |
| 4 | Invite your colleagues | [users-and-invitations.md](../customer-portal/organisation-settings/users-and-invitations.md) | Yes |
| 5 | Connect your own system | [api-keys.md](../customer-portal/organisation-settings/api-keys.md) | Yes |
| 6 | Create your first position | [creating-and-editing-a-position.md](../customer-portal/positions/creating-and-editing-a-position.md) | Yes |

- Each item shows done or not done. The checklist stays on the admin's home page until every
  item is done or it is dismissed, and can be reopened from the organisation's settings.
- Only organisation admins see it.

## An invited colleague

1. **Receives an email** naming who invited them, the organisation, the team and their role.
2. **Opens the link,** sets a password and their language.
3. **Lands on their team's positions.** If there are none yet: an empty page that says what a
   position is and, for a recruiter or manager, a button to create one. A viewer is told that
   positions will appear here when a recruiter creates them.

## Empty pages

Every page that can be empty says what belongs there and offers the next step to whoever is
allowed to take it.

| Page | When empty, it says | And offers |
|---|---|---|
| Positions | What a position is | Create a position |
| A position with no approved criteria | That nobody is assessed until criteria are approved | Review the criteria |
| A board with no applicants | The ways applicants arrive | Upload CVs; how to connect your system |
| Comments | Nothing has been said yet | The comment box |

## Rules

- **Retention is decided before the first CV.** It is the one setting an admin cannot skip,
  because the answer is owed to applicants from the first upload.
- **No sample data in a customer's organisation.** A made-up applicant among real ones is one
  somebody will one day treat as real. Our demo organisation is where examples live.
- **An invitation is for one person, one use, seven days.** After that it is sent again.
- **A password alone is not how an organisation admin logs in for long:** see the undecided
  list.

## Undecided

- **Two-factor login:** required for organisation admins, offered to everyone, or neither at
  the start.
- **Single sign-on,** which large customers will ask for at this exact step.
- **Password rules.**

## Not now

A product tour with pop-ups. Importing users from a file.
