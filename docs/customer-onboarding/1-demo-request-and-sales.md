# 1. Demo request and sales

There is no sign-up. A company asks for a demo, and we decide together whether to go on.

Status: `Planned`.

```mermaid
flowchart LR
    A[1. Demo request<br/>and sales] --> B[2. Contract and<br/>agreements]
    B --> C[3. We create the<br/>organisation]
    C --> D[4. First login<br/>and setup]
    D --> E[5. Kickoff<br/>and pilot]
    E --> F[6. Renewal and<br/>offboarding]
```

## The demo request form

On our public website. Nothing else there leads into the product.

| Field | Required | Why we ask |
|---|---|---|
| Name, work email | Yes | Who to answer. A private email address is accepted but asked about |
| Company, country | Yes | Whether we can serve them: language, where their data must be |
| Company size | Yes | One team or many |
| Open positions a year, roughly | Yes | Which plan they are near |
| How applications reach them today | No | Upload or API: what the pilot will need |
| Anything else | No | |

Submitting creates a lead in the console
([managing-organisations.md](../internal-operations-console/managing-organisations.md)) and
sends the person a confirmation.

## What happens to a lead

| State | Means | Who moves it on |
|---|---|---|
| New | Just arrived | Account manager, within a working day |
| Contacted | We answered; a date is being found | |
| Demo booked | | |
| Demo done | Both sides know what they saw | |
| Agreement sent | [2-contract-and-agreements.md](2-contract-and-agreements.md) | |
| Signed | Ready for an organisation | |
| Declined | We said no, with the reason | Account manager |
| Lost | They said no, or went quiet | Account manager, after a stated time |

## The demo

- 30 to 45 minutes, in a video meeting between us and the prospect, in the demo organisation.
- The whole flow once: a position, its criteria edited and approved, CVs added, the board, one
  applicant's evidence, a comparison, a comment.
- Then their side: how applications arrive, which teams hire, who decides, what their legal
  people will ask.
- It ends with a proposal for a pilot: which teams, which openings, how long, how CVs get in.

## Rules

- **The demo runs on CVs we wrote.** Never a real applicant's, ours or theirs. A prospect who
  wants to see their own CVs has to sign first.
- **Every lead gets an answer,** including a no.
- **We say no when we cannot serve them:** a language the model does not handle, data that
  must stay outside the EU, an expectation that the product decides for them.
- **Nothing a prospect tells us goes into the product.** A lead is a row in the console, not
  an organisation.

## Undecided

- **Who we say no to on size:** is a five-person company a customer?
- **How long a lead stays** before it is marked lost, and deleted.
- **Who gives demos.**

## Not now

Signing up without us. A free trial. A recorded demo instead of a live one.
