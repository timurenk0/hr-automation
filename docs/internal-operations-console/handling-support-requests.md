# Handling support requests

How we help a customer when we cannot look at their applicants. Requests are answered from
numbers and codes. When that is not enough, the customer shows us on their own screen.

Status: `Planned`.

## How a request reaches us

By email to our support address, or to the customer's account manager. Each becomes a
request on the console's Support page.

| Field | |
|---|---|
| Organisation, who asked | |
| What they asked | In our words. We do not paste applicant details into it, and ask customers not to send them |
| State | Open, Waiting for customer, Solved |
| Owner | The staff member |
| Linked failures | Codes from the organisation's Failures tab |

## What we can answer from the console

| The customer says | We look at | Usually |
|---|---|---|
| "An applicant is stuck" | Failures by step and code; the queue | A scrape timed out, or the model was slow. Run again |
| "An evaluation failed" | The diagnostic code | A quote was not found in the source; run again. Many at once: the model or the criteria |
| "LinkedIn is missing" | Scrape codes | The profile is private or gone, or the provider is down |
| "A CV was refused" | The upload's reason | Password-protected, or a scan |
| "Someone cannot log in" | The user's state; the invitation's expiry | Send the invitation again |
| "The API returns an error" | The key's state and last use; the error code | A revoked key, a closed position, the plan's limit |
| "We are at our limit" | Usage | Raise it, with the account manager |

## When that is not enough

The customer shows us. They join a video meeting, share their own screen, and open what they
want us to look at. We explain what we see; they make any change themselves.

There is no way for a customer to let our staff into their organisation, and we do not build
one. A team of three cannot run a process of granting, scoping, timing and auditing access,
and a door that opens on request is one we would have to guard.

## Rules

- **We never log in to a customer's organisation.** Not with their permission, not for a
  minute.
- **The customer controls what we see.** They choose what to open, and stop sharing when they
  are done.
- **Nothing we see is kept.** No recording, no screenshot in the request, no quote in a chat.
  The request records what we concluded.
- **A failure must explain itself.** Every time we need a screen share to understand a
  failure, the code was not good enough, and that is a bug to fix. With no way in, good codes
  are the whole of our support.
- **Emergencies are different and rarer:** direct access to production takes two people, is
  recorded, and the organisations touched are told
  ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).

## Undecided

- **How fast we answer,** and whether that is in the contract.
- **A place in the portal to write to us,** instead of email.
- **Whether the Support page is needed at all at the start,** or a shared inbox is enough for
  three people.

## Not now

Access to a customer's organisation granted by the customer. Phone support. Staff making
changes on a customer's behalf. A public help centre.
