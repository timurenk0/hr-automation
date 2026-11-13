# Users and roles

Everyone who touches the product, on the customer's side and on ours.

Status: `Planned`. The code has no users today.

## At the customer

| Role | Covers | Typically | Can |
|---|---|---|---|
| Organisation admin | The whole organisation | Head of HR, or IT | Teams, users, API keys, retention, export, deletion. Sees every team |
| Team manager | One team | The lead recruiter of a department | The team's members, plus everything a recruiter can |
| Recruiter | One team | A recruiter | Positions, criteria, applicants, stages, comments, comparison |
| Viewer | One team | A hiring manager | Read, comment, vote. Moves no card |

- A user belongs to one organisation, and can be in several of its teams with a different
  role in each.
- An organisation always has at least one admin.
- What each role may do on each page is in
  [portal-map-and-permissions.md](../customer-portal/portal-map-and-permissions.md).

## Outside the portal, at the customer

| Who | Does |
|---|---|
| The company's developer | Connects the company's system to the API, once |
| The company's system | Sends each application through the API |
| Legal or data protection officer | Reviews the agreement and the list of who else sees data, before signing |

## At our company

| Role | Does | Works in |
|---|---|---|
| Account manager | Demos, agreements, creating the organisation, kickoff, check-ins | The console's leads and organisations pages |
| Support | Answers a customer's request, from error codes and numbers, or by the customer showing us on their own screen | The console's support page |
| Engineer on call | Watches failures and queues; emergency access with a second person | The console's monitoring page |
| Owner | Manages staff accounts and plans | All of it |

None of them can read a customer's applicants
([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).

## The applicant

Not a user. They applied to the company, not to us. Their CV and public profiles are
processed here, which is why
[data-protection-and-gdpr.md](../security-and-privacy/data-protection-and-gdpr.md) exists.

## Undecided

- **Whether a team manager is needed at the start,** or organisation admin, recruiter and
  viewer are enough for the first customers.
- **Whether one of our people can hold two staff roles.** With a team this small, they will.
