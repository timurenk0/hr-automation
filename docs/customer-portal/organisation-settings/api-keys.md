# API keys

Where an organisation admin makes the keys its own system uses to send applicants, and sets
where we should send news back. What the keys can call is in
[customer-integration-api/](../../customer-integration-api/authentication-and-api-keys.md).

Status: `Planned`.

## Who can use it

Organisation admins only.

## What is on the page

Organisation → API keys and webhooks.

**Keys**

| Column | |
|---|---|
| Name | Given by the admin: "Careers page", "Personio sync" |
| Starts with | The first characters, to tell keys apart |
| Permission | `ingest`, or `ingest` and `read` |
| Teams | Which teams it may act in |
| Created | By whom, when |
| Last used | When, and from which address |
| State | Active, revoked |

**Webhook endpoints**

| Column | |
|---|---|
| Address | Where we send events. `https` only |
| Events | Which ones |
| Last delivery | When, and whether it was accepted |

## What you can do

| Action | What happens |
|---|---|
| Create a key | Name, permission, teams. The key is shown once, to copy. We keep only a hash |
| Revoke a key | It stops working at once. Not reversible: make a new one |
| Change a key's teams | At once |
| Add a webhook endpoint | An address and events. We show a signing secret once |
| Send a test event | A sample event to the address, and what came back |
| Remove an endpoint | We stop sending |

## Rules

- **A key is shown once.** We cannot show it again because we do not have it.
- **`ingest` is the default; `read` is a decision.** A key that can read evaluations reads
  personal data, and the page says so when the box is ticked.
- **A key belongs to the organisation, not to the admin who made it.** It keeps working when
  that person leaves. Revoking is always deliberate.
- **A key acts in the teams it was given and no others.** It is never a way round a role.
- **Every key shows when it was last used.** One that has never been used, or not for months,
  is one to revoke.
- **Making, changing and revoking a key is in the organisation's activity.**

## Undecided

- **An expiry date on a key,** optional or forced.
- **Restricting a key to the customer's own network addresses.**
- **How many keys an organisation may have.**

## Not now

Keys made by anyone other than an organisation admin. Keys that manage users or teams.
