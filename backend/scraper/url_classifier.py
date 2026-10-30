from dataclasses import dataclass
import re
import unicodedata
from typing import Literal
from urllib.parse import quote, unquote, urlsplit

from scraper.scraper import ProviderId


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
    provider: ProviderId
    kind: Literal["github_profile", "github_repository", "linkedin_profile"]
    canonical_url: str
    identity: str


def classify_url(url: str) -> URLClassification | None:
    """Recognize supported public resources without trusting stored platform labels."""
    if not isinstance(url, str) or not url or "\\" in url:
        return None
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        return None
    if re.search(r"%(?![0-9a-fA-F]{2})", url):
        return None

    try:
        parsed = urlsplit(url)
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
        path = unquote(parsed.path, errors="strict")
    except (ValueError, UnicodeError):
        return None

    if not path.startswith("/"):
        return None
    parts = path[1:].removesuffix("/").split("/")

    if host in {"github.com", "www.github.com"}:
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

        identity = "/".join(parts).lower()
        return URLClassification(
            provider="github",
            kind="github_profile" if len(parts) == 1 else "github_repository",
            canonical_url=f"https://github.com/{identity}", identity=identity,
        )

    if len(parts) != 2 or parts[0] != "in":
        return None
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
