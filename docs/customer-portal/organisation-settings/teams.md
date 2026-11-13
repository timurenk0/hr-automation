# Teams

A team is a group that hires together. Its members see its positions and applicants, and
nobody else in the company does.

Status: `Planned`.

## Who can use it

Organisation admins create, rename and delete teams. Team managers manage their own team's
members ([users-and-invitations.md](users-and-invitations.md)).

## What is on the page

Organisation → Teams lists every team.

| Column | |
|---|---|
| Name | |
| Members | Count, and how many in each role |
| Positions | Open, and in total |
| Created | When, and by whom |

Opening a team shows its members with their roles, and its positions.

## What you can do

| Action | Who | What happens |
|---|---|---|
| Create a team | Organisation admin | A name, and optionally its first members. The name is unique in the organisation |
| Rename | Organisation admin, team manager | Shown everywhere at once |
| Add a member | Organisation admin, team manager | An existing user, with a role; or an invitation to someone new |
| Change a member's role | Organisation admin, team manager | |
| Remove a member | Organisation admin, team manager | They lose the team's positions at once. Their comments and votes stay, with their name |
| Move a position to another team | Organisation admin | Its applicants, comments and activity move with it. The old team loses sight of it; the new team gains it; followers who are not in the new team stop following |
| Delete a team | Organisation admin | Only when it has no positions |

## Rules

- **One team exists from the start,** named after the organisation. A company that never
  needs a second never has to learn the word.
- **A position belongs to exactly one team.** An applicant is seen through its position, so by
  one team.
- **A user can be in several teams, with a different role in each.** A recruiter in
  Engineering can be a viewer in Sales.
- **Organisation admins see every team** without being a member. Someone has to be able to
  move a position, answer a deletion request, and take over when a manager leaves.
- **A team with positions cannot be deleted.** Move or delete its positions first. Deleting a
  team must never be how applicants disappear.
- **A team always has someone who can manage it:** a team manager, or failing that the
  organisation's admins.
- **The plan may cap the number of teams.** At the cap, Create is disabled and says why.

## Undecided

- **Private positions inside a team,** for an opening that only two people should know about.
- **Whether a team manager may delete a position,** or only an organisation admin.

## Not now

Teams inside teams. A position shared between two teams. A user who sees a team's positions
without being a member.
