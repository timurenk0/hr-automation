from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from scraper.provider_registry import ProviderRegistry
from scraper.url_classifier import classify_url


@pytest.mark.parametrize("url, provider, kind, identity", [
    ("https://github.com/alice", "github", "github_profile", "alice"),
    ("HTTP://WWW.GitHub.COM:80/Alice/?tab=repositories#top", "github", "github_profile", "alice"),
    ("https://github.com:443/Owner/Project/?ref=x#readme", "github", "github_repository", "owner/project"),
    ("https://www.github.com/owner/.github", "github", "github_repository", "owner/.github"),
    ("https://www.linkedin.com/in/Alice-123/", "linkedin_apify", "linkedin_profile", "alice-123"),
    ("http://LINKEDIN.com/in/alice?trk=profile#experience", "linkedin_apify", "linkedin_profile", "alice"),
    ("https://linkedin.com/in/jos%C3%A9", "linkedin_apify", "linkedin_profile", "josé"),
])
def test_valid_url_variants(url, provider, kind, identity):
    classification = classify_url(url)

    assert classification is not None
    assert classification.provider == provider
    assert classification.kind == kind
    assert classification.identity == identity
    assert "?" not in classification.canonical_url
    assert "#" not in classification.canonical_url
    assert classify_url(classification.canonical_url) == classification


@pytest.mark.parametrize("url", [
    "https://github.com/topics/python", "https://github.com/settings/profile",
    "https://github.com/orgs/example", "https://github.com/search", "https://github.com/login",
    "https://github.com/alice/project/issues", "https://github.com/alice//",
    "https://github.com/-alice", "https://github.com/alice--bob", "https://github.com/alice-",
    "https://github.com/" + "a" * 40, "https://github.com/alice/..",
    "https://github.com/alice/%2e%2e", "https://github.com/alice/a%2fb",
    "https://linkedin.com/company/example", "https://linkedin.com/jobs/view/123",
    "https://linkedin.com/in/alice/details", "https://linkedin.com/in/",
    "https://linkedin.com/in/../alice", "https://linkedin.com/in/alice%2fbob",
    "https://linkedin.com/in/%00alice", "https://linkedin.com/in/%FF",
    "https://example.com/profile", "https://github.com.evil.com/user",
    "https://fakegithub.com/user", "https://linkedin.com.evil.com/in/alice",
    "https://github.com@evil.com/alice", "https://evil@github.com/alice",
    "https://:password@github.com/alice", "https://@github.com/alice",
    "https://github.com:8443/alice", "http://github.com:443/alice",
    "https://github.com:80/alice", "https://github.com:/alice",
    "https://github.com:bad/alice", "https://github.com:70000/alice",
    "https://github.com./alice", "https://%67ithub.com/alice",
    "https://gıthub.com/alice", "https://127.0.0.1/alice", "https://[::1]/alice",
    "https://github.com\\@evil.com/alice", "https://github.com/alice\n",
    "\thttps://github.com/alice", "https://github.com/alice%zz",
    "github.com/alice", "//github.com/alice", "https:///alice", "https://[broken/alice",
    "ftp://github.com/alice", "javascript:alert(1)", "",
])
def test_unsupported_and_malicious_urls(url):
    assert classify_url(url) is None


@pytest.mark.parametrize("platform", ["github", "github.com", "linkedin", "unknown", None])
def test_classification_depends_only_on_saved_url(platform):
    github, linkedin = Mock(), Mock()
    registry = ProviderRegistry(github=github, linkedin_apify=linkedin)
    saved = SimpleNamespace(platform=platform, url="https://github.com/example")

    assert registry.resolve(registry.classify(saved.url)) is github
    saved.url = "https://example.com/profile"
    assert registry.resolve(registry.classify(saved.url)) is None
    saved.url = "https://www.linkedin.com/in/alice"
    assert registry.resolve(registry.classify(saved.url)) is linkedin


@pytest.mark.parametrize("url, expected", [
    ("https://github.com/alice", "github"),
    ("https://github.com/alice/repository", "github"),
    ("https://www.linkedin.com/in/alice", "linkedin_apify"),
])
def test_registry_resolves_injected_adapters(url, expected):
    github, linkedin = Mock(), Mock()
    registry = ProviderRegistry(github=github, linkedin_apify=linkedin)

    assert registry.resolve(registry.classify(url)) is (github if expected == "github" else linkedin)
    github.execute.assert_not_called()
    linkedin.execute.assert_not_called()


def test_registry_rejects_forged_classifications():
    registry = ProviderRegistry()
    classification = registry.classify("https://github.com/alice")
    assert classification is not None

    assert registry.resolve(replace(classification, canonical_url="https://evil.com/alice")) is None
    assert registry.resolve(replace(classification, provider="linkedin_apify")) is None
    assert registry.resolve(None) is None


def test_default_registry_construction_has_no_external_effects():
    with (
        patch("httpx.AsyncClient", side_effect=AssertionError("Unexpected HTTP client")),
        patch("apify_client.ApifyClientAsync", side_effect=AssertionError("Unexpected Apify client")),
        patch("scraper.adapters.apify.apify_actor_runner.get_settings", side_effect=AssertionError("Unexpected settings")),
    ):
        registry = ProviderRegistry()

    assert registry.resolve(registry.classify("https://github.com/alice")) is not None
    assert registry.resolve(registry.classify("https://linkedin.com/in/alice")) is not None
