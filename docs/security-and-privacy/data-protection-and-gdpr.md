# Data protection and GDPR

A CV is personal data, and so is everything scraped from it. This page is what a customer's
legal and IT people will ask, and what follows from it for the product. It is a checklist for
someone qualified to review, not legal advice.

Status: `Planned`.

## Whose data it is

| | |
|---|---|
| The applicant | It is about them. They applied to the company, not to us |
| The company | The controller: it decides why the applicant's data is processed |
| Us | The processor: we handle it for the company, under a data processing agreement |

No agreement, no real CVs ([2-contract-and-agreements.md](../customer-onboarding/2-contract-and-agreements.md)).

## What an applicant may ask the company, and how the product answers

| The applicant asks | The company does |
|---|---|
| What do you hold about me? | Finds the applicant; exports them: CV, profiles, evaluations, comments, votes |
| Delete it | Deletes the applicant ([data-retention-and-export.md](../customer-portal/organisation-settings/data-retention-and-export.md)) |
| Correct it | Corrects the name and contact details; uploads a new CV |
| How was I assessed? | Shows the criteria, each assessment and its quoted evidence |
| Was this decided by a machine? | No. A person moved the card; the activity says who |

## Rules

- **A person decides.** The product ranks and explains; it never rejects, shortlists or
  contacts anyone. Decisions made only by a machine about someone's employment are restricted
  under GDPR Article 22, and the screens must not present a score as a verdict.
- **Protected characteristics stay out.** Age, gender, ethnicity, religion, disability,
  family status and their stand-ins are not criteria, even when a job description asks for
  them ([position-criteria.md](../candidate-evaluation/position-criteria.md)). The model's
  instructions already say so; saying so is not the same as it being true, and it needs a
  test with CVs written to provoke it.
- **Every score can be explained.** An evaluation keeps its criteria version, the quoted
  evidence and the exact input it was made from, unchanged.
- **Only what the applicant pointed to.** We fetch the profiles a CV links to. We never
  search for a person.
- **Data has an end date.** Applicants are deleted a set time after their position closes;
  the organisation chooses the time, within a maximum.
- **Deletion is complete:** the CV and its file, links, profiles, evaluations, comments,
  votes. The tables already cascade from the document; nothing deletes one yet.
- **One company never sees another's, one team never another's, and we do not see it
  either** ([separation-between-companies-and-teams.md](separation-between-companies-and-teams.md),
  [what-our-staff-can-see.md](what-our-staff-can-see.md)).
- **Stored and processed in the EU.**
- **Encrypted in transit and at rest; backups; a record of who did what; a named contact for
  incidents,** and a promise of how fast a customer hears about one.
- **The company tells its applicants** that it uses us. The agreement says so, and we give
  them wording they can use.

## Undecided

- **LinkedIn.** Whether scraping it through a third party, in a service we sell, is
  acceptable under LinkedIn's terms and under the law. It needs an answer before the first
  paying customer, because the product is weaker without it.
- **The EU AI Act.** Software used to assess job applicants is in its high-risk category,
  which brings duties: human oversight, record keeping, documentation, testing for bias.
  Which apply to us, and from when, needs checking.
- **The retention period's default and maximum.**
- **A works council.** In Germany it usually has a say when a company introduces software
  like this. Customers will ask what we can give them for that conversation.
- **A data protection officer** of our own, and whether we need one.

## Not now

Certification (ISO 27001, SOC 2). A page where an applicant sees or deletes their own data.
