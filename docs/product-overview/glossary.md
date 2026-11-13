# Glossary

One word for one thing. Use these in code, screens and documents; do not invent a second word
for something on this list.

| Word | Means | Not |
|---|---|---|
| Organisation | One customer company, at its own address | "Workspace", "tenant", "account" |
| Team | A group inside an organisation that hires together and sees only its own positions | "Department", "group" |
| User | A person at a customer who logs in to the portal | |
| Staff | A person at our company who logs in to the console | "Admin" on its own |
| Organisation admin | The user role that manages an organisation | "Admin" on its own |
| Position | One opening: a title, a job description, criteria | "Job", "vacancy", "role" |
| Applicant | One CV in one position | "Candidate" in screens. The code's `Candidate…` classes predate this list |
| CV | The document an applicant sent | "Resume" |
| Criteria | What a position's applicants are assessed against: each with a weight and whether it is a must-have | "Rubric", "requirements" |
| Must-have | A criterion the position cannot do without | "Knock-out" |
| Evaluation | One assessment of one applicant against one version of the criteria | "Analysis", "review" |
| Evidence | An exact quote from the CV or a profile that supports an assessment | |
| Score | 0 to 100, calculated from the criteria; empty when a criterion could not be judged | "Rating", "match" |
| Processing state | Where the system is with an applicant: queued, parsing, scraping, evaluating, done, failed | "Status" |
| Stage | Where the hiring is with an applicant: New, Shortlisted, Interview, Offer, Hired | "Status" |
| Rejected | An applicant taken off the board by a person | A stage |
| Board | A position's applicants as cards in columns, one column per stage | |
| Profile | What was scraped from a GitHub or LinkedIn link in the CV | |
| Customer content | Everything a customer put in or we derived from it: CVs, profiles, evaluations, job descriptions, comments | |
| Portal | What users see at `company.<our-domain>` | "App", "dashboard" |
| Console | What staff see at `admin.<our-domain>` | "Admin panel", "back office" |
| Pilot | A customer's first, time-limited period on agreed openings | "Trial" |

"Status" is avoided because an applicant has two: use *processing state* or *stage*.
