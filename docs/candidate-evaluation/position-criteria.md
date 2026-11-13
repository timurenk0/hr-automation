# Position criteria

What a position's applicants are assessed against. The model drafts them from the job
description; a recruiter edits and approves; every applicant is then judged on exactly those.

Status: `Planned`. Today the model writes new criteria inside every evaluation, so two
applicants for one opening can be judged on different ones and their scores do not compare.

## A criterion

| Field | |
|---|---|
| Name | "Production Python experience" |
| Description | What meeting it looks like, in a sentence or two |
| Weight | 0 to 100. A position's weights total 100 |
| Must-have | Yes or no |

## How criteria come to be

1. **Drafted.** When a position is created, the model reads the job description and proposes
   criteria. Its instructions today already say: take them only from the job description,
   make them distinct, weight them by the stated priorities, and mark as required only what
   the job description calls mandatory.
2. **Edited.** A recruiter changes names, descriptions and weights, marks must-haves, removes
   some, adds their own ([creating-and-editing-a-position.md](../customer-portal/positions/creating-and-editing-a-position.md)).
3. **Approved.** A version is saved: the criteria, who approved, when. The position opens.

## Versions

| | |
|---|---|
| A version is never edited | A change is a new version |
| An evaluation names its version | So it can always be explained |
| A new version makes older evaluations outdated | They are kept and marked; a re-run is offered |
| Only evaluations of the same version are compared | [side-by-side-comparison.md](../customer-portal/applicants/side-by-side-comparison.md) |

## Rules

- **A person approves; the model proposes.** Nothing is assessed against criteria nobody read.
- **Weights total 100 when the recruiter approves.** Checked on the page, not asked of the
  model on every evaluation. This removes one of the two ways an evaluation is rejected today
  ([scoring-and-evidence-checks.md](scoring-and-evidence-checks.md)).
- **A must-have does not change the arithmetic.** It is shown apart from the score, and an
  unmet one is flagged whatever the score.
- **Protected characteristics cannot be criteria.** Age, gender, ethnicity, religion,
  disability, family status and their stand-ins are refused when a draft contains them and
  when a recruiter types them, and the page says why
  ([data-protection-and-gdpr.md](../security-and-privacy/data-protection-and-gdpr.md)).
- **A criterion must be something a CV or a profile can show.** "Team player" cannot be
  quoted. The page warns about criteria that are likely to come back unknown for everyone.
- **Editing the job description never replaces criteria by itself.** It offers a new draft.

## What changes in the evaluation

The model stops inventing criteria. It is given the approved list and returns, for each, a
status, an explanation and evidence. Smaller output, fewer ways to be wrong, and the same
yardstick for everyone.

## Undecided

- **Who may approve:** any recruiter, or the team manager.
- **How many criteria.** Too few says little; too many, and each weighs nothing. Five to ten
  is the guess.
- **How "likely to come back unknown" is detected.**
- **Criteria in the job description's language or the organisation's.**

## Not now

A library of criteria shared across positions. Criteria the model weights differently per
applicant. Scoring scales other than met, partial, not met, unknown.
