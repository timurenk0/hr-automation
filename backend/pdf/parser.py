from dataclasses import dataclass
from io import BytesIO
from ipaddress import ip_address
from pathlib import Path
import re
from urllib.parse import urlsplit

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from pdf.exceptions import PDFEncryptedError, PDFInvalidError
from pdf.identifier import HeadingCollector, normalize_identifier
from scraper.url_classifier import classify_url


_HOST_ALIASES = {
    "www.github.com": "github.com",
    "www.linkedin.com": "linkedin.com",
}


# Keep the original URL alongside its platform identifier. The service uses
# these values to create a PDFLink; category is reserved for later classification.
@dataclass(slots=True)
class ExtractedLink:
    url: str
    platform: str = "other"
    category: str | None = None


# Return the display identifier, text, and links so the service can normalize the
# text and save the document with all its links in one transaction.
@dataclass(slots=True)
class ExtractData:
    identifier: str
    links: list[ExtractedLink]
    content: str = ""


# Validate the hostname from urlsplit() and preserve its complete normalized form
# for URL identity. Platform metadata is classified separately.
def _validate_and_normalize_hostname(hostname: str) -> str:

    try:
        # IP addresses need their own validation and canonical representation.
        return str(ip_address(hostname))
    except ValueError:
        # Convert international domain names to ASCII and normalize hostname
        # casing. Only the hostname changes; the original URL stays untouched.
        original_hostname = hostname
        hostname = hostname.encode("idna").decode("ascii").lower().rstrip(".")
        labels = hostname.split(".")

        # urlsplit() does not validate DNS names. Check the total length and
        # each label's length and characters without contacting the host.
        if len(hostname) > 253 or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        ):
            raise ValueError("Invalid hostname")

        # Provider hosts must already use an approved spelling apart from casing.
        # Reject trailing dots and Unicode mappings instead of relabelling them.
        if _classify_platform(hostname) != "other" and original_hostname.lower() != hostname:
            raise ValueError("Invalid provider hostname")

        return hostname


def _classify_platform(hostname: str) -> str:
    if hostname in {"github.com", "www.github.com"}:
        return "github"
    if hostname in {"linkedin.com", "www.linkedin.com"}:
        return "linkedin"

    return "other"


class PDFParser:
    # Open a byte stream or file path once and keep its reader for extraction.
    def __init__(self, file: str | BytesIO, *, filename: str | None = None):
        self.filename = filename if filename is not None else (Path(file).name if isinstance(file, str) else "Document")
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
    # with platform identifiers. Document-wide deduplication happens in parse().
    def extract_links(self, page_object) -> list[ExtractedLink]:
        return [link for link, _ in self._extract_links_with_identity(page_object)]

    # Retain the validated identity with each link so parse() does not need to
    # split its URL or normalize its hostname a second time.
    def _extract_links_with_identity(self, page_object) -> list[tuple[ExtractedLink, tuple]]:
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
                if "\\" in uri or any(
                    char.isspace() or ord(char) < 32 or ord(char) == 127 for char in uri
                ):
                    continue
                if re.search(r"%(?![0-9a-fA-F]{2})", uri):
                    continue

                try:
                    # Parse URL components to exclude non-web schemes and
                    # missing hosts, then validate the port and hostname.
                    parsed = urlsplit(uri)
                    if (
                        parsed.scheme.lower() not in ("http", "https")
                        or not parsed.hostname
                        or parsed.netloc.endswith(":")
                    ):
                        continue

                    # Accessing port validates its syntax and range.
                    port = parsed.port
                    hostname = _validate_and_normalize_hostname(parsed.hostname)
                    platform = _classify_platform(hostname)
                    # Alias only explicitly approved hosts, retaining the full
                    # normalized hostname for all other domains.
                    identity_host = _HOST_ALIASES.get(hostname, hostname)
                    # Preserve the existing scraper-eligibility distinction in identity.
                    identity = (
                        parsed.scheme.lower(),
                        identity_host,
                        classify_url(uri) is not None,
                        port,
                        parsed.username,
                        parsed.password,
                        parsed.path,
                        parsed.query,
                        parsed.fragment,
                    )
                except (ValueError, UnicodeError):
                    continue

                # Preserve the URL exactly as extracted, including path casing;
                # store its platform identifier separately.
                links.append((ExtractedLink(url=str(uri), platform=platform), identity))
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
            heading = None

            for index, page in enumerate(self.reader.pages):
                # Collect each page separately; scanned or blank pages may
                # have no extractable text and contribute an empty string.
                if index == 0:
                    heading = HeadingCollector(page)
                    page_texts.append(page.extract_text(visitor_text=heading.visit) or "")
                else:
                    page_texts.append(page.extract_text() or "")

                for link, identity in self._extract_links_with_identity(page):
                    # Keep the first occurrence of each URL identity, retaining
                    # complete hosts and distinct paths such as /Alice and /alice.
                    if identity not in seen_urls:
                        seen_urls.add(identity)
                        links.append(link)

            # Join text once with page separators. Text normalization and
            # database persistence remain the service's responsibility.
            identifier = heading.choose(self.filename) if heading else normalize_identifier(self.filename) or "Document"
            return ExtractData(identifier=identifier, links=links, content="\n\n".join(page_texts))
        except PdfReadError as error:
            # Some PDF corruption appears only when pages are extracted.
            raise PDFInvalidError() from error
