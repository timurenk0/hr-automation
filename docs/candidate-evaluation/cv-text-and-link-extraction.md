# CV text and link extraction

The first step: turning an uploaded PDF into text and a list of links.

Status: `Built`, on `main`, in `backend/pdf`. The parts under "To change" are not.

## What it does

1. Checks the upload: a filename, a PDF or generic binary content type, not empty, at most
   10 MiB.
2. Reads the PDF with `pypdf` and extracts the text of every page.
3. Collects every clickable link in the PDF. An address that is only written out as text,
   without being a link, is not found.
4. Saves the text in `pdf_documents` and one row per link in `pdf_links`, in one transaction.

## What is refused

| Code | Status | When |
|---|---|---|
| `PDF_INVALID_FILENAME` | 422 | The filename is blank |
| `PDF_EMPTY_UPLOAD` | 422 | The file is empty |
| `PDF_UNSUPPORTED_MEDIA_TYPE` | 415 | The content type is neither PDF nor generic binary |
| `PDF_UPLOAD_TOO_LARGE` | 413 | Over 10 MiB |
| `PDF_INVALID` | 422 | It cannot be read as a PDF |
| `PDF_ENCRYPTED` | 422 | The PDF is password-protected |

What a recruiter sees for each is in
[adding-applicants-by-upload.md](../customer-portal/applicants/adding-applicants-by-upload.md).

## Links

Each link is saved with a label: `github`, `linkedin`, `reddit` or `other`.

- **The label is a first guess from the address.** Whether a link can be scraped is decided
  again, strictly, at scrape time
  ([github-and-linkedin-scraping.md](github-and-linkedin-scraping.md)).
- **Every link is kept,** scrapable or not. A portfolio site is shown on the applicant as a
  link we did not read.
- **A link appears once per document.**

## Rules

- **All or nothing.** The document and its links are saved together. A failure saves neither.
- **A PDF that cannot be read never becomes an applicant.**
- **Empty text is valid.** A PDF with no extractable text is saved with empty content.
- **Whitespace is tidied; nothing else is changed.** The evidence check later needs quotes to
  match this text exactly, so it is not rewritten or corrected.

## To change

- **Keep the original file.** Today the PDF is read in memory and gone when the request ends,
  so it can be neither shown nor read again. It is to be stored, encrypted with the
  organisation's key.
- **Belong to an applicant.** A document today belongs to nothing.
- **Recognise the same file twice** in one position, by its content.
- **Warn about a scan.** Empty text from a PDF with pages is almost always an image; the
  recruiter is told instead of getting an evaluation of nothing.
- **Find addresses written as plain text.** Many CVs print `github.com/name` without making
  it a link, and that profile is never scraped.
- **Find the applicant's name and contact details,** which the board needs. Only the filename
  is known today.
- **Run in the worker,** not inside the request.

## Undecided

- **How the name is found:** a rule over the first lines, or the model.
- **OCR for scanned CVs.**
- **Word documents.**
- **CVs in two columns or with tables,** where extracted text comes out in the wrong order.
  How often this breaks the evidence check is not known.

## Not now

Extracting structured fields such as years of experience into columns. Photos.
