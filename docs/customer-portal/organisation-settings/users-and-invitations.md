# Users and invitations

Who is in the organisation, in which teams, in which roles, and how they got there.

Status: `Planned`.

## Who can use it

Organisation admins, for the whole organisation. Team managers, for their own team, from the
team's page ([teams.md](teams.md)).

## What is on the page

Organisation → Users and invitations has two lists.

**Users**

| Column | |
|---|---|
| Name, email | |
| Teams and roles | One line per team |
| Organisation admin | Yes or no |
| State | Active, deactivated |
| Last active | Date |

**Pending invitations**

| Column | |
|---|---|
| Email | |
| Team and role | What they will get |
| Invited by, on | |
| Expires | Seven days after it was sent |

## What you can do

| Action | Who | What happens |
|---|---|---|
| Invite | Organisation admin; team manager into their team | Email, team, role. Several emails at once get the same team and role. An email that is already a user is added to the team with no invitation |
| Send again | Whoever may invite | A new link; the old one stops working |
| Revoke an invitation | Whoever may invite | The link stops working |
| Change a role in a team | Organisation admin, that team's manager | At once |
| Make or unmake an organisation admin | Organisation admin | Not the last one |
| Deactivate a user | Organisation admin | They cannot log in; their sessions end; their API keys are untouched, because keys belong to the organisation |
| Reactivate | Organisation admin | Their teams and roles are as they were |
| Remove from the organisation | Organisation admin | The user is gone. Their comments, votes and activity stay under their name, marked as a former member |

## Rules

- **Nobody joins without an invitation.** There is no "request access", and no joining by
  having the company's email domain.
- **An invitation is for one address, one use, seven days.**
- **The last organisation admin cannot be removed, deactivated or demoted.**
- **Deactivate, then remove.** Deactivating is the answer to "they have left the company":
  immediate, and reversible if it was a mistake.
- **What someone wrote stays when they leave.** A hiring decision must still be explainable
  after the recruiter who made it has gone.
- **A user's email is their login and is not changed by the user.** An organisation admin
  changes it, and the user confirms the new address.
- **The plan may cap users.** At the cap, Invite is disabled and says why.

## Undecided

- **Single sign-on,** which would replace invitations and passwords for a customer who has it.
- **Whether a deactivated user counts against the plan.**

## Not now

Importing users from a file. Guests from outside the company, such as an external recruiter.
