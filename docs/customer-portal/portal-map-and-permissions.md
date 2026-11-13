# Portal map and permissions

Every page of the portal at `company.<our-domain>`, and what each role may do.

Status: `Planned`. The frontend today is an upload form on `main`, and an applicants list and
applicant view with placeholder data on `feat/frontend`.

## The pages

```text
company.<our-domain>
├── Log in · Accept invitation · Reset password
├── Positions                         home; the teams you are in
│   └── A position
│       ├── Board                     cards by stage
│       ├── Table                     the same applicants as rows
│       ├── Rejected
│       ├── Criteria
│       ├── Compare
│       └── Position settings
│           └── An applicant
│               ├── Evaluation
│               ├── Profiles
│               ├── CV
│               ├── Comments and votes
│               └── Activity
├── My settings                       profile, language, password, notifications
└── Organisation                      organisation admins only
    ├── Details
    ├── Teams
    ├── Users and invitations
    ├── Data: retention, export, deletion
    ├── API keys and webhooks
    ├── Usage
    └── Activity
```

Always visible: the organisation's name, a team switcher for users in more than one team, and
the user's own menu.

## Who may do what

| | Viewer | Recruiter | Team manager | Organisation admin |
|---|---|---|---|---|
| See a team's positions and applicants | Their teams | Their teams | Their teams | All teams |
| Comment, mention, vote, follow | Yes | Yes | Yes | Yes |
| Create and edit a position; approve criteria | | Yes | Yes | Yes |
| Add applicants | | Yes | Yes | Yes |
| Move a card; reject; bring back | | Yes | Yes | Yes |
| Re-run an evaluation; refresh a scrape | | Yes | Yes | Yes |
| Delete an applicant | | Yes | Yes | Yes |
| Close, reopen, archive a position | | Yes | Yes | Yes |
| Delete a position | | | Yes | Yes |
| Add and remove the team's members | | | Yes | Yes |
| Create teams; move a position between teams | | | | Yes |
| Invite into the organisation; deactivate a user | | | | Yes |
| API keys, retention, export | | | | Yes |
| Delete the organisation | | | | Yes |

## Rules

- **A page you may not see does not exist for you.** It is absent from the menus, and its
  address answers as not found.
- **A button you may not press is not shown,** not shown greyed out. The exception is a
  limit: a full plan or a closed position shows the button disabled, and says why.
- **Permissions are checked by the backend.** What the frontend hides is a courtesy.
- **Every list is the teams you are in.** An organisation admin sees all teams, and can filter.
- **The address always carries the position and the applicant,** so a link in an email or a
  comment opens the right thing after login.

## Undecided

- **A search across all positions and applicants.**
- **A home page other than the positions list:** what is waiting for me, across positions.
- **Mobile.** Reading and commenting on a phone is likely wanted; the board is not.

## Not now

A page for applicants. Dashboards and reports. Custom roles.
