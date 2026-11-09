from dataclasses import dataclass
import re
import unicodedata
from typing import Literal
from urllib.parse import quote, unquote, urlsplit

from scraper.scraper import ProviderId


# Reject these first path segments: /topics/python is a site page, not a
# repository owned by a user named "topics".
GITHUB_ROUTES = frozenset({
    "about", "account", "apps", "blog", "business", "codespaces", "collections",
    "contact", "copilot", "customer-stories", "dashboard", "enterprise", "events",
    "explore", "features", "issues", "join", "login", "logout", "marketplace",
    "new", "notifications", "organizations", "orgs", "pricing", "pulls", "readme",
    "repositories", "resources", "search", "security", "sessions", "settings",
    "showcases", "signup", "site", "solutions", "sponsors", "topics", "trending",
})


@dataclass(frozen=True, slots=True)
class URLClassification:
    # The registry uses provider to choose an adapter; adapters use kind to
    # distinguish resources and identity to match returned records to targets.
    # canonical_url is rebuilt for provider requests; the saved URL is unchanged.
    provider: ProviderId
    kind: Literal["github_profile", "github_repository", "linkedin_profile"]
    canonical_url: str
    identity: str


# Inspect a saved or provider-returned URL without making network requests.
# Return its provider, resource kind, canonical URL, and matching identity;
# return None for unsupported or invalid URLs. Resource existence is not checked.
def classify_url(url: str) -> URLClassification | None:
    """Recognize supported public resources without trusting stored platform labels."""
    # Reject empty/non-string input and literal backslashes, which downstream
    # clients may interpret as path separators.
    if not isinstance(url, str) or not url or "\\" in url:
        return None
    # Reject whitespace and control characters before urlsplit can strip them.
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        return None
    # Each percent escape must contain two hexadecimal digits: accept %20,
    # but reject incomplete escapes such as %2 and malformed ones such as %zz.
    if re.search(r"%(?![0-9a-fA-F]{2})", url):
        return None

    try:
        parsed = urlsplit(url)
        # Accept HTTP and HTTPS only. Reject embedded credentials, including
        # empty credentials such as https://@github.com/alice.
        if parsed.scheme not in {"http", "https"}:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        # Allow an omitted port or the scheme's default: HTTP 80 or HTTPS 443.
        # Accessing parsed.port also raises ValueError for invalid port values.
        default_port = 443 if parsed.scheme == "https" else 80
        if parsed.port is not None and parsed.port != default_port:
            return None
        # Reject a missing authority or an explicitly empty port, such as :/alice.
        if not parsed.netloc or parsed.netloc.endswith(":"):
            return None
        host = parsed.hostname
        # Hostname casing is normalized by urlsplit. Require an exact listed
        # host; github.com.evil.com, IP addresses, and trailing dots are rejected.
        if host not in {"github.com", "www.github.com", "linkedin.com", "www.linkedin.com"}:
            return None
        # Decode the path once before splitting it. Encoded slashes (%2F) and
        # dots (%2E) must pass the same path rules as their literal forms.
        path = unquote(parsed.path, errors="strict")
    except (ValueError, UnicodeError):
        # Malformed URL components, ports, or UTF-8 escapes make it unsupported.
        return None

    if not path.startswith("/"):
        return None
    
    # /alice/ and /alice have the same segments. Remove only one trailing slash,
    # so repeated or interior slashes still produce empty segments to reject.
    # Queries and fragments are excluded because they do not select a resource.
    parts = path[1:].removesuffix("/").split("/")

    if host in {"github.com", "www.github.com"}:
        # Accept /alice or /alice/project. Reject deeper paths such as
        # /alice/project/issues; this scraper handles profiles and repositories.
        if len(parts) not in {1, 2}:
            return None
        owner = parts[0]
        # Owners must be 1-39 ASCII letters, digits, or hyphens, with an
        # alphanumeric first and last character. Reject consecutive hyphens
        # and reserved site routes regardless of casing.
        if (
            not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?", owner)
            or "--" in owner or owner.lower() in GITHUB_ROUTES
        ):
            return None
        # Repository names allow 1-100 ASCII letters, digits, dots, underscores,
        # or hyphens. Reject the standalone path segments "." and "..".
        if len(parts) == 2 and (
            not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", parts[1])
            or parts[1] in {".", ".."}
        ):
            return None

        # Lowercase the owner/repository identity and rebuild an HTTPS URL on
        # github.com, dropping www, explicit ports, queries, and fragments.
        identity = "/".join(parts).lower()
        return URLClassification(
            provider="github",
            kind="github_profile" if len(parts) == 1 else "github_repository",
            canonical_url=f"https://github.com/{identity}", identity=identity,
        )

    # Only LinkedIn hosts remain. Accept exactly /in/<profile>, excluding
    # company pages, jobs, and deeper paths such as /in/alice/details.
    if len(parts) != 2 or parts[0] != "in":
        return None
    # Apply NFC Unicode normalization, then casefold for profile matching:
    # Alice-123 becomes alice-123, and percent-encoded names are already decoded.
    identity = unicodedata.normalize("NFC", parts[1]).casefold()
    # The normalized profile ID must contain 1-100 Unicode letters or numbers,
    # hyphens, or underscores. Empty IDs, dots, spaces, and separators fail.
    if not 1 <= len(identity) <= 100 or not all(
        char.isalnum() or char in "-_" for char in identity
    ):
        return None

    # Re-encode the validated ID for an HTTPS URL on www.linkedin.com, keeping
    # hyphens and underscores literal and omitting queries and fragments.
    return URLClassification(
        provider="linkedin_apify", kind="linkedin_profile",
        canonical_url=f"https://www.linkedin.com/in/{quote(identity, safe='-_')}",
        identity=identity,
    )
