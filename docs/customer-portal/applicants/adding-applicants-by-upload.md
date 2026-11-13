# Adding applicants by upload

A recruiter drops a folder of CVs onto a position. The other way in, a company's own system
sending them, is in [customer-integration-api/](../../customer-integration-api/endpoints.md).

Status: `Partly built`. One PDF per request can be uploaded on `main`, to no position.
Everything else here is `Planned`.

## Who can use it

Recruiters, team managers and organisation admins, on an open position.

## What is on the page

**Add applicants**, on the position's board, opens a panel.

| Part | Shows |
|---|---|
| Drop area | Drop files or a folder, or choose them |
| File list | One line per file: name, size, and its result |
| Summary | How many accepted, how many refused, how many the plan has left this period |

## A file's result

| Result | Means |
|---|---|
| Accepted | An applicant was created and is queued |
| Already here | The same file is already an applicant of this position. Nothing was added; the line links to it |
| Not a PDF | |
| Empty | |
| Too large | Over 10 MiB |
| Password-protected | It cannot be read |
| Unreadable | It is a PDF, but damaged |
| No text found | Accepted, with a warning: it is probably a scan, and will be assessed on its links alone, or not at all |
| Plan limit reached | Not added. Says so once, for all the files after the limit |

## What happens next

1. Each accepted file becomes an applicant in `New`, processing state `queued`.
2. The panel can be closed. Cards appear on the board and fill in as each is processed
   ([kanban-board.md](kanban-board.md)).
3. When the whole batch is done, the uploader is emailed how many succeeded and how many
   failed ([notification-types.md](../email-notifications/notification-types.md)).

## Rules

- **Each file is judged by itself.** Ninety good CVs are not refused because ten are bad.
- **The reason is next to the file,** in words, not as a code.
- **The same file twice is one applicant.** Compared by content, within the position. The
  same CV in another position is a different application and is accepted.
- **A scan is accepted with a warning, not refused and not silently assessed.** Today an
  image-only CV uploads with empty text and nobody is told.
- **The original file is kept,** encrypted, so it can be shown beside the evidence and read
  again if extraction improves. Today it is thrown away.
- **Only an open position accepts applicants.**
- **The name comes from the CV,** and can be corrected on the applicant. Until it is found,
  the card shows the filename.

## Undecided

- **How many files in one go.**
- **Word documents,** which arrive often.
- **Scanned CVs:** reading them with OCR instead of warning.
- **A zip file.**
- **How the name is found:** by the model during evaluation, or by a rule before it.

## Not now

Applicants typed in by hand without a CV. Importing a spreadsheet of applicants.
