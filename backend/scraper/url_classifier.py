from dataclasses import dataclass
import re
import unicodedata
from typing import Literal
from urllib.parse import quote, unquote, urlsplit

from scraper.scraper import ProviderId


# These site routes can resemble owner names but do not identify scrape targets.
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
    # Canonical identity lets adapters match provider records to requested URLs;
    # the original saved URL and platform label remain unchanged.
    provider: ProviderId
    kind: Literal["github_profile", "github_repository", "linkedin_profile"]
    canonical_url: str
    identity: str


# Classify a saved or provider-returned URL; unsupported or unsafe URLs return None.
def classify_url(url: str) -> URLClassification | None:
    """Recognize supported public resources without trusting stored platform labels."""
    # Reject ambiguous syntax before parsing so different clients cannot interpret
    # whitespace, backslashes, or malformed percent escapes differently.
    if not isinstance(url, str) or not url or "\\" in url:
        return None
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        return None
    if re.search(r"%(?![0-9a-fA-F]{2})", url):
        return None

    try:
        parsed = urlsplit(url)
        # Only public HTTP(S) URLs on exact approved hosts are eligible. Credentials
        # and nondefault ports must never influence downstream provider requests.
        if parsed.scheme not in {"http", "https"}:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        default_port = 443 if parsed.scheme == "https" else 80
        if parsed.port is not None and parsed.port != default_port:
            return None
        if not parsed.netloc or parsed.netloc.endswith(":"):
            return None
        host = parsed.hostname
        if host not in {"github.com", "www.github.com", "linkedin.com", "www.linkedin.com"}:
            return None
        # Validate the decoded path so escaped separators cannot bypass segment checks.
        path = unquote(parsed.path, errors="strict")
    except (ValueError, UnicodeError):
        return None

    if not path.startswith("/"):
        return None
    # Ignore a single trailing slash; repeated or interior empty segments remain
    # subject to validation. Queries and fragments do not identify the resource.
    parts = path[1:].removesuffix("/").split("/")

    if host in {"github.com", "www.github.com"}:
        # GitHub targets have one owner segment and optionally one repository.
        # Reserved site routes and invalid names must not reach the scraper.
        if len(parts) not in {1, 2}:
            return None
        owner = parts[0]
        if (
            not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?", owner)
            or "--" in owner or owner.lower() in GITHUB_ROUTES
        ):
            return None
        if len(parts) == 2 and (
            not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", parts[1])
            or parts[1] in {".", ".."}
        ):
            return None

        # GitHub identities are case-insensitive; rebuild a canonical HTTPS URL
        # from validated segments rather than forwarding arbitrary URL components.
        identity = "/".join(parts).lower()
        return URLClassification(
            provider="github",
            kind="github_profile" if len(parts) == 1 else "github_repository",
            canonical_url=f"https://github.com/{identity}", identity=identity,
        )

    # The host allowlist leaves only LinkedIn here. Support personal profiles,
    # excluding company, job, and other page types.
    if len(parts) != 2 or parts[0] != "in":
        return None
    # Normalize equivalent Unicode spellings and casing for source matching,
    # then encode the validated identity when rebuilding its canonical URL.
    identity = unicodedata.normalize("NFC", parts[1]).casefold()
    if not 1 <= len(identity) <= 100 or not all(
        char.isalnum() or char in "-_" for char in identity
    ):
        return None

    return URLClassification(
        provider="linkedin_apify", kind="linkedin_profile",
        canonical_url=f"https://www.linkedin.com/in/{quote(identity, safe='-_')}",
        identity=identity,
    )
