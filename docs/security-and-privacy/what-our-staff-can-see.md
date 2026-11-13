# What our staff can see

The software reads applicant data in order to process it. No employee or engineer of ours
can. This is a promise we sell on, so it is built in from the first table.

Status: `Planned`.

## What is protected

**Customer content:** CV files and text, extracted links, scraped profiles, criteria,
evaluations and their evidence, applicants' names and contact details, job descriptions,
comments and votes.

**What staff do see:** an organisation's name and address, its users' names and emails, its
plan, and numbers: how many positions, how many applicants, how many failed and with which
code. Enough to bill, to support and to keep the service running
([console-overview-and-staff-roles.md](../internal-operations-console/console-overview-and-staff-roles.md)).

## How it is kept

- **Encrypted with a key per organisation.** Customer content is encrypted by the
  application before it reaches the database or file storage, and decrypted only inside a
  request or a job that belongs to that organisation.
- **The keys are not in the database.** They are in a key store that the application can use
  and a person cannot read from.
- **No staff screen shows customer content.** There is no "log in as the customer".
- **Logs carry ids and codes, never content.** Not a filename, not a quote, not an error
  message that might contain one. The evaluation diagnostics already work this way.
- **No routine access to production.** In an emergency it takes two people, it is recorded,
  and the organisations touched are told afterwards.
- **Backups are encrypted with the same keys.**
- **The model is ours.** A CV sent to an outside AI service is one another company's staff
  could read ([self-hosted-language-model.md](../candidate-evaluation/self-hosted-language-model.md)).
- **Emails and webhooks carry no customer content.**
- **We test and tune on CVs we wrote,** never on a customer's.

## When we need to see something

We do not. There is no way for a customer to let our staff into their organisation, and we
do not build one: with a team as small as ours, a door that opens on request is a door we
would have to guard.

- **Most questions are answered from codes and numbers**
  ([handling-support-requests.md](../internal-operations-console/handling-support-requests.md)).
- **For the rest, the customer shows us.** They share their own screen in a meeting, open
  what they want us to see, and stop sharing when they are done. They stay in control of
  what we see, and nothing is stored on our side.

## What we say

- **We say:** "Nobody at our company can view your applicants."
- **We never say** it is technically impossible. The software holds the keys while it works;
  someone with full control of the servers could, in principle, misuse that. The controls make
  it difficult and visible, not impossible. Only an installation on the customer's own
  servers could promise more.

## Who else sees something

| Who | What | Why |
|---|---|---|
| Apify | The address of a LinkedIn profile, and the public profile it returns | LinkedIn scraping is part of the service |
| GitHub | Requests from our servers for a public profile or repository | GitHub scraping |
| The hosting provider | Encrypted data, and the machines it is processed on | It runs there |
| The email provider | A recipient, a position's title and a count | Notifications |

Customers get this list with the agreement, and are told before it changes
([2-contract-and-agreements.md](../customer-onboarding/2-contract-and-agreements.md)).

## Undecided

- **Which key store,** and who at our company can administer it. That person is the limit of
  the promise.
- **Who the two people are** for emergency access.
- **Whether an engineer debugging the model may see a failing input** from our own test CVs
  only, always. The answer should be yes; it needs saying.

## Not now

Keys the customer holds and can revoke. An installation on the customer's own servers. Both
are the answer for a customer who needs more than this, at a price.
