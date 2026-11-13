# Console overview and staff roles

Our own tool at `admin.<our-domain>`: where we take a company from a demo request to a
running organisation, and keep it running. It shows numbers and codes. It never shows a
customer's applicants.

Status: `Planned`. Nothing of it exists.

## Who uses it

| Staff role | Does | Pages |
|---|---|---|
| Account manager | Leads, demos, agreements, creating organisations, check-ins, renewals | Leads, Organisations, Plans |
| Support | Answers customers' requests | Organisations (read), Support |
| Engineer on call | Watches the service; emergency access with a second person | Monitoring, Organisations (read) |
| Owner | Staff accounts, plans, everything above | All |

## The pages

```text
admin.<our-domain>
├── Leads                 demo requests, through to signed
├── Organisations         every customer: state, plan, usage, failures
│   └── An organisation   overview · usage · people · failures · notes · history
├── Plans                 what each plan includes
├── Support               open requests from customers
├── Monitoring            queues, failures by code, the model, scraping, email
└── Staff                 our own accounts and roles
```

| Page | Detail |
|---|---|
| Leads, Organisations | [managing-organisations.md](managing-organisations.md) |
| Plans, usage | [plans-usage-and-invoicing.md](plans-usage-and-invoicing.md) |
| Support | [handling-support-requests.md](handling-support-requests.md) |
| Monitoring | [monitoring-failures-and-queues.md](monitoring-failures-and-queues.md) |

## What the console can and cannot show

| Shows | Never shows |
|---|---|
| An organisation's name, address, state, plan, dates | A CV, its text or its file |
| Its users' names, emails, roles, last login | A profile, an evaluation, a score, a quote |
| Counts: teams, positions, applicants, by state | An applicant's name or contact details |
| Failures: which step, which code, when | A job description or a criterion |
| Usage against the plan | A comment or a vote |

The rule and its reasons are in
[what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md).

## Rules

- **There is no "log in as the customer".** Not for support, not for a demo, not for an
  engineer. The one way to see a customer's content is for the customer to show it to us on
  their own screen.
- **Staff accounts are separate from users.** A different login page, a different table, no
  shared session. Someone at a customer can never become staff by a bug in a role check.
- **Two-factor login for every staff account.** No exceptions.
- **Everything staff do is recorded,** and what touches an organisation appears in that
  organisation's own activity
  ([activity-history.md](../customer-portal/team-collaboration/activity-history.md)).
- **Staff see only what their role needs.** Support cannot change a plan; an account manager
  cannot grant themselves emergency access.
- **The console is reachable only by staff:** its address is not linked from anywhere public.

## Undecided

- **Whether the console is its own frontend** or a section of the portal's code built
  separately.
- **Restricting it to our office network or a VPN.**
- **How staff accounts are created and removed** when someone joins or leaves us.

## Not now

Customers seeing the console. A mobile version. Sales reporting and forecasts.
