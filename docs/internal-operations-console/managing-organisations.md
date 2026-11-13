# Managing organisations

How we keep track of every company: first as a lead, then as an organisation through its
pilot, its subscription and its end.

Status: `Planned`.

## Leads

One row per demo request ([1-demo-request-and-sales.md](../customer-onboarding/1-demo-request-and-sales.md)).

| Column | |
|---|---|
| Company, contact, country, size | From the form |
| State | New, Contacted, Demo booked, Demo done, Agreement sent, Signed, Declined, Lost |
| Owner | The account manager |
| Next step, and when | |
| Notes | Ours. Nothing a customer's applicants could appear in |

| Action | What happens |
|---|---|
| Change state; set next step; add a note | |
| Attach the signed documents | Stored against the lead |
| Create organisation | Only from `Signed`. Opens the form in [3-creating-the-organisation.md](../customer-onboarding/3-creating-the-organisation.md), filled in from the lead |
| Decline, or mark lost | With a reason |

## The organisations list

| Column | |
|---|---|
| Name, address | |
| State | Pilot, Active, Suspended, Ended |
| Plan | |
| Pilot or contract end | Highlighted inside 60 days |
| Teams, users | Counts, against the plan's caps |
| Applicants this period | Against the plan's limit |
| Failures, last 7 days | A count; highlighted when unusual |
| Last activity | When any user last did something |
| Our contact | |

Filter by state, plan, our contact; search by name or address. Demo and test organisations
are marked and hidden by default.

## An organisation's states

| State | Users can | The API | How it gets here |
|---|---|---|---|
| Pilot | Everything | Works | Created |
| Active | Everything | Works | A pilot that ended in a subscription |
| Suspended | Not log in | Refuses | By us: non-payment or misuse. Data kept |
| Ended | Read and export, for the grace period | Refuses | The contract's end date |
| Deleted | | | After the grace period. Only a record that it existed remains |

## An organisation's page

| Tab | Shows |
|---|---|
| Overview | State, plan, dates, our contact, counts |
| Usage | Applicants per period, by source; teams and users over time |
| People | Organisation admins and users: name, email, roles, last login. For reaching the right person |
| Failures | By step and code, over time. No content |
| Notes | Ours: what was agreed, what they asked for |
| History | Everything staff did to this organisation |

## What we can do

| Action | Who | What happens |
|---|---|---|
| Send the first admin's invitation again, or to a corrected address | Account manager | |
| Change the plan or its limits | Account manager | [plans-usage-and-invoicing.md](plans-usage-and-invoicing.md) |
| Extend a pilot; convert to Active | Account manager | A new date; a note with why |
| Suspend; lift a suspension | Owner | Organisation admins are emailed first, with the reason |
| End early, at the customer's request | Account manager | Sets the end date. The portal's own deletion flow does the rest |
| Change our contact | Account manager | |

## Rules

- **We never create, edit or delete anything inside an organisation.** No team, no position,
  no user beyond the first invitation. The organisation's admins do.
- **We cannot delete a customer's data from here.** Deletion is started by the customer, or
  by the contract's end date. An account manager cannot remove a customer by a slip.
- **Suspension is announced, never silent.**
- **Every action here appears in the organisation's own activity,** under the staff member's
  name.
- **People are shown so we can reach them,** not to manage them.

## Undecided

- **Whether leads live here or in an ordinary sales tool,** with only the signed ones
  entering the console.
- **What counts as misuse,** and who decides a suspension.
- **Whether a suspended organisation's applicants keep ageing** towards deletion.

## Not now

Merging organisations. Moving one to another region. Bulk actions across organisations.
