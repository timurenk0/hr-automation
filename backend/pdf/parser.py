from dataclasses import dataclass
from io import BytesIO
from ipaddress import ip_address
from pathlib import Path
import re
from urllib.parse import urlsplit

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from pdf.exceptions import PDFEncryptedError, PDFInvalidError


# Keep the original URL alongside its normalized hostname. The service uses
# these values to create a PDFLink; category is reserved for later classification.
@dataclass(slots=True)
class ExtractedLink:
    url: str
    platform: str | None = None
    category: str | None = None


# Return extracted text and links together so the service can normalize the
# text and save the document with all its links in one transaction.
@dataclass(slots=True)
class ExtractData:
    links: list[ExtractedLink]
    content: str = ""


# Take the hostname from urlsplit(), validate it, and return a consistent value
# for grouping links: GitHub.COM becomes github.com, including in platform.
def _validate_and_normalize_hostname(hostname: str) -> str:

    try:
        # IP addresses need their own validation and canonical representation.
        return str(ip_address(hostname))
    except ValueError:
        # Convert international domain names to ASCII and normalize hostname
        # casing. Only the hostname changes; the original URL stays untouched.
        hostname = hostname.encode("idna").decode("ascii").lower().rstrip(".")
        labels = hostname.split(".")

        # urlsplit() does not validate DNS names. Check the total length and
        # each label's length and characters without contacting the host.
        if len(hostname) > 253 or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        ):
            raise ValueError("Invalid hostname")

        return hostname


class PDFParser:
    # Open a byte stream or file path once and keep its reader for extraction.
    def __init__(self, file: str | BytesIO):
        self.reader = self.__load_pdf(file)

    # Turn a supported input into a PdfReader, reject encrypted documents,
    # and translate recognized file-reading failures into PDF feature errors.
    @staticmethod
    def __load_pdf(file: str | BytesIO) -> PdfReader:
        try:
            # Uploads already arrive as bytes in memory; local files also need
            # path and extension checks before opening.
            if isinstance(file, BytesIO):
                reader = PdfReader(file)
            else:
                basepath = Path(__file__).resolve().parent
                path = Path(basepath / file).resolve(strict=True)

                if not path.is_file():
                    raise PDFInvalidError()
                if path.suffix.lower() != ".pdf":
                    raise PDFInvalidError()

                reader = PdfReader(str(path), strict=True)

            # Apply the same encryption policy to uploaded and local PDFs.
            if reader.is_encrypted:
                raise PDFEncryptedError()

            return reader
        except (OSError, PdfReadError) as error:
            # Preserve the original failure for debugging while exposing a
            # feature exception that the HTTP handler can safely describe.
            raise PDFInvalidError() from error

    # Read one page's clickable link annotations and return valid HTTP(S) URLs
    # with normalized hostnames. Document-wide deduplication happens in parse().
    def extract_links(self, page_object) -> list[ExtractedLink]:
        links = []
        annotations = page_object.get("/Annots")

        if not annotations:
            return links

        for annotation_ref in annotations:
            try:
                # Resolve the annotation reference and ignore annotations that
                # are not links, such as notes or form fields.
                annotation = annotation_ref.get_object()
                if (
                    not isinstance(annotation, dict)
                    or annotation.get("/Subtype") != "/Link"
                ):
                    continue

                # A link can navigate within the PDF. Keep only URI actions
                # that provide an external address.
                action = annotation.get("/A")
                if action is None:
                    continue

                action = action.get_object()
                if not isinstance(action, dict) or action.get("/S") != "/URI":
                    continue

                uri = action.get("/URI")
                if not isinstance(uri, str) or not uri:
                    continue

                # urlsplit silently strips some control characters; reject them first.
                if any(
                    char.isspace() or ord(char) < 32 or ord(char) == 127
                    for char in uri
                ):
                    continue

                try:
                    # Parse URL components to exclude non-web schemes and
                    # missing hosts, then validate the port and hostname.
                    parsed = urlsplit(uri)
                    if (
                        parsed.scheme.lower() not in ("http", "https")
                        or not parsed.hostname
                    ):
                        continue

                    # Accessing port validates its syntax and range.
                    parsed.port
                    platform = _validate_and_normalize_hostname(parsed.hostname)
                except (ValueError, UnicodeError):
                    continue

                # Preserve the URL exactly as extracted, including path casing;
                # store its normalized hostname separately as platform.
                links.append(ExtractedLink(url=str(uri), platform=platform))
            except PdfReadError:
                # A broken individual annotation does not invalidate the PDF.
                continue

        return links

    # Combine all pages into one result for the service: keep page boundaries
    # in the text and remove duplicate links across the whole document.
    def parse(self) -> ExtractData:
        try:
            page_texts = []
            links: list[ExtractedLink] = []
            seen_urls: set[tuple] = set()

            for page in self.reader.pages:
                # Collect each page separately; scanned or blank pages may
                # have no extractable text and contribute an empty string.
                page_texts.append(page.extract_text() or "")

                for link in self.extract_links(page):
                    parsed = urlsplit(link.url)

                    # Scheme and hostname are case-insensitive; paths, queries,
                    # fragments and credentials retain their original case.
                    identity = (
                        parsed.scheme.lower(),
                        link.platform,
                        parsed.port,
                        parsed.username,
                        parsed.password,
                        parsed.path,
                        parsed.query,
                        parsed.fragment,
                    )

                    # Keep the first occurrence of each URL identity, retaining
                    # distinct paths such as /Alice and /alice.
                    if identity not in seen_urls:
                        seen_urls.add(identity)
                        links.append(link)

            # Join text once with page separators. Text normalization and
            # database persistence remain the service's responsibility.
            return ExtractData(links=links, content="\n\n".join(page_texts))
        except PdfReadError as error:
            # Some PDF corruption appears only when pages are extracted.
            raise PDFInvalidError() from error
