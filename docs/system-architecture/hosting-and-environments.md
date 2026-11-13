# Hosting and environments

Where it runs. Almost nothing here is decided, and nothing is deployed.

Status: `Partly built`. It runs on a developer's machine, with Docker Compose or directly
([backend/README.md](../../backend/README.md)). CI builds the backend image and runs its tests
on every pull request.

## Addresses

| Address | Serves |
|---|---|
| `company.<our-domain>` | The portal, one address per organisation |
| `admin.<our-domain>` | The console |
| `api.<our-domain>` | The customer API |

- **The portal's address is chosen with the customer** when we create the organisation
  ([3-creating-the-organisation.md](../customer-onboarding/3-creating-the-organisation.md)).
  `admin`, `api`, `www`, `app`, `mail`, `status` and our own name are never given out.
- **One certificate for all organisation addresses,** so a new customer needs no deployment.

## Environments

| Environment | For | Data |
|---|---|---|
| Local | Development | CVs we wrote |
| Staging | Trying a release, and running demos | CVs we wrote |
| Production | Customers | Theirs |

- **Customer content never leaves production.** No copy to staging, none to a laptop.
- **The demo organisation lives in staging,** so a demo cannot touch a customer.

## Requirements already fixed

- **In the EU:** the database, the file storage, the model server and the backups
  ([data-protection-and-gdpr.md](../security-and-privacy/data-protection-and-gdpr.md)).
- **A machine with a GPU** for the model, paid for whether or not anyone uploads
  ([self-hosted-language-model.md](../candidate-evaluation/self-hosted-language-model.md)).
- **A key store** for the per-organisation keys, separate from the database
  ([what-our-staff-can-see.md](../security-and-privacy/what-our-staff-can-see.md)).
- **No secret has a default.** A missing one stops the application at startup.

## Undecided

- **The hosting provider.**
- **How it is deployed:** containers on one machine, or an orchestrator.
- **Backups:** how often, kept how long, and how a deleted applicant leaves them.
- **The email provider.**
- **Who is called when production breaks,** and how they find out.
