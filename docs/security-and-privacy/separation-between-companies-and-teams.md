# Separation between companies and teams

One deployment serves every customer. Nothing of one organisation is visible to another, and
inside an organisation nothing of one team is visible to another.

Status: `Planned`. The API has no authentication today, and every document sits in one
shared space.

## Between organisations

- **The address names the organisation before anyone logs in.** A login at one company's
  address never opens another's, whatever the credentials.
- **Every row of customer content carries its organisation,** even where it could be reached
  through a parent. A missing join must not be able to leak a row.
- **Every request is checked against it, in one place.** Not in each endpoint: a new endpoint
  must be safe before its author has thought about it.
- **Something in another organisation is not found, never forbidden.** "Forbidden" says it
  exists.
- **Ids are random.** They cannot be guessed, and say nothing about how many a company has.
- **Nothing is shared, including what we fetched.** The same LinkedIn profile in two
  companies' CVs is scraped and stored twice. A shared copy would mean one company's upload
  shapes what another sees, and one company's deletion would have to leave data behind.
- **Each organisation has its own encryption key**
  ([what-our-staff-can-see.md](what-our-staff-can-see.md)). A row read with the wrong
  organisation's key does not decrypt.
- **Files are stored under the organisation,** and fetched only through the application,
  never by a public link.
- **The model keeps nothing between requests.** One applicant's text is never in another's
  prompt, in the same organisation or a different one.
- **Jobs carry the organisation,** and the worker handles one job's content at a time.
- **API keys and webhooks belong to one organisation.**
- **Emails go only to an organisation's own users.**

## Between teams

- **A position belongs to one team; an applicant is reached through its position.**
- **A user sees the positions of the teams they are in.** Search, lists, counts, mentions and
  notifications are limited the same way. A count that includes another team's applicants is
  a leak.
- **Organisation admins see every team.** They are the company's own, and someone must be
  able to answer a deletion request or take over a team.
- **Something in another team is not found.**
- **Moving a position moves who can see it,** at once, including its followers.
- **An API key acts in the teams it was given.**

## How we know it holds

- **A test for every endpoint:** with two organisations and two teams, each asks for the
  other's things and gets not found. A new endpoint without that test does not merge.
- **The check is in one place,** so there is one thing to review.
- **An outside security test** before the first customer, and after large changes.

## Undecided

- **Enforcing it in the database as well,** with row-level rules, so a mistake in the
  application still cannot cross organisations.
- **A separate database per organisation,** for a customer who demands it.
- **Whether organisation admins should see every team by default,** or be added to teams like
  anyone else.

## Not now

A user in several organisations. Sharing a position between organisations. Data stored
outside the EU for a customer elsewhere.
