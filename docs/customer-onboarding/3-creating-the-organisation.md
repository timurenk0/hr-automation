# 3. Creating the organisation

Once the agreement is signed, an account manager creates the customer's organisation in the
console and invites its first admin. It takes a few minutes.

Status: `Planned`.

## What the account manager enters

From the signed lead, on the console's organisations page
([managing-organisations.md](../internal-operations-console/managing-organisations.md)):

| Field | Notes |
|---|---|
| Organisation name | As the customer writes it |
| Address | The part before `.<our-domain>`. Lowercase letters, digits and hyphens; 3 to 40 characters; not taken; not reserved |
| Default language | English or German. Each user can change their own |
| Plan and its limits | From the contract |
| Pilot end date | From the contract |
| First admin | Name and work email |
| Our contact | The account manager who owns this customer |

## What the system creates

1. The organisation, in the state `Pilot`.
2. Its encryption key ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).
3. One team, named after the organisation. A company that never needs teams never sees the
   word.
4. An invitation to the first admin, as organisation admin of the organisation and team
   manager of that team.
5. A record in the console of who created it, and when.

## The invitation email

To the first admin: who we are, their address, and a link to set a password. It is good for
seven days and for one use. The account manager can send it again, or to a corrected address,
from the console.

## Rules

- **We create an empty organisation.** A container and one invitation. No position, no
  applicant, no sample data: everything in it is put there by the customer.
- **We cannot open it afterwards.** The console shows that it exists and, later, numbers
  about it. To see inside, the customer has to show us, on their own screen.
- **The address does not change.** Renaming would break every link the customer has saved and
  every email we sent. The organisation's name can.
- **One organisation per customer.** A company that wants its subsidiaries kept apart gets
  teams, or a second contract.
- **Only from a signed lead.** The console does not offer "create" without one, except for
  our own demo and test organisations, which are marked as such.

## Undecided

- **Whether a company can have its own domain** (`hiring.company.com`) instead of ours.
- **Which words are reserved** beyond `admin`, `api`, `www`, `app`, `mail`, `status`.

## Not now

A customer creating a second organisation by itself. Moving data between organisations.
