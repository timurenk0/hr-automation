# Documentation

One folder per area of the product, one page per feature or screen. Find the folder for what
you are working on; you should not need to read the others.

| Folder | What is in it | Read it if you work on |
|---|---|---|
| [product-overview/](product-overview/what-the-product-is.md) | What the product is, who uses it, the words we use | Anything. Start here |
| [system-architecture/](system-architecture/services-and-background-jobs.md) | The services, the background jobs, the tables, where it runs | The backend and its deployment |
| [customer-onboarding/](customer-onboarding/1-demo-request-and-sales.md) | A company's path from a demo request to a team using it, and out again, in order | Sales, onboarding, and the screens on both sides of it |
| [customer-portal/](customer-portal/portal-map-and-permissions.md) | What a company's users see at `company.<our-domain>`: every page, what is on it, who can do what | The frontend, and the backend behind it |
| [candidate-evaluation/](candidate-evaluation/pipeline-overview-and-states.md) | Reading a CV, scraping profiles, criteria, scoring, the model | The pipeline and the AI |
| [internal-operations-console/](internal-operations-console/console-overview-and-staff-roles.md) | Our own tool at `admin.<our-domain>`: setting up, billing, supporting and watching over companies | The operator side |
| [customer-integration-api/](customer-integration-api/authentication-and-api-keys.md) | The API a customer's own system calls | Integrations |
| [security-and-privacy/](security-and-privacy/separation-between-companies-and-teams.md) | Who can see what: between companies, between teams, and us | Anything that stores or shows customer content |

How to run the code is in [backend/README.md](../backend/README.md).

## How a page is written

Every page starts with what the thing is, in a sentence or two, and a status:

| Status | Means |
|---|---|
| `Built` | In the code. The page says on which branch if it is not `main` |
| `Partly built` | Some of it is. The page says which part |
| `Planned` | Not built yet. The page describes what we intend to build |

Then, in this order, leaving out what does not apply:

1. **Who can use it:** which roles.
2. **What is on the page:** the fields, columns or cards, in a table.
3. **What you can do:** each action, who may, and what happens.
4. **Rules:** a bold sentence that states the rule, then the reason. The reason matters most:
   it tells the next person whether their case is an exception.
5. **Undecided:** questions nobody has answered. When one is decided, write the answer into
   the page and remove the entry.
6. **Not now:** what we deliberately left out, so nobody builds it by accident or asks again.

## Conventions

- **One page, one feature.** When a page grows a second subject, split it.
- **A name says whose thing it is and what it is.** `kanban-board.md`, never `misc.md`.
- **Say it once.** Link to the page that owns a rule instead of repeating it. Two copies drift.
- **The page changes in the same pull request as the code.** A decision changes the page, not
  a chat thread.
- **A plan is written as if decided,** with the status saying it is not built yet. If you
  disagree, change the page in a pull request and argue there.
- **No customer content in an example.** Use made-up names and the CVs we wrote ourselves.
