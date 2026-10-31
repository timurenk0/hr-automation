import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from scraper.adapters.github_scraper import GithubScraper
from scraper.scraper import ScrapeTarget


@pytest.fixture
def github_http(monkeypatch):
    original_client = httpx.AsyncClient
    calls = []

    def install(handler):
        def record(request):
            calls.append(request)
            return handler(request)

        monkeypatch.setattr(
            "scraper.adapters.github_scraper.httpx.AsyncClient",
            lambda **kwargs: original_client(transport=httpx.MockTransport(record), **kwargs),
        )
        return calls

    return install


def profile_response(request):
    if request.url.path.endswith("/repos"):
        return httpx.Response(200, json=[{
            "name": "project", "description": "Example", "stargazers_count": 3,
            "language": "Python", "topics": ["api"],
        }])
    return httpx.Response(200, json={"login": "alice", "bio": "Developer", "followers": 12})


def test_profile_keeps_existing_payload_and_target_identity(github_http, github_profile_payload):
    calls = github_http(profile_response)
    target = ScrapeTarget(uuid4(), "https://WWW.GitHub.COM/Alice/?ref=x#top")
    result = asyncio.run(GithubScraper().execute([target]))[0]

    assert result.link_id == target.link_id
    assert result.provider == "github"
    assert result.status == "succeeded"
    assert result.data == github_profile_payload
    assert result.error_code is None
    assert [str(request.url) for request in calls] == [
        "https://api.github.com/users/alice", "https://api.github.com/users/alice/repos",
    ]


def test_repository_keeps_existing_payload(github_http, github_repo_payload):
    def handler(request):
        if request.url.host == "raw.githubusercontent.com":
            return httpx.Response(200, content=b"# Project")
        if request.url.path.endswith("/languages"):
            return httpx.Response(200, json={"Python": 1234})
        return httpx.Response(200, json={"default_branch": "main", "topics": ["api"]})

    calls = github_http(handler)
    target = ScrapeTarget(uuid4(), "https://github.com/alice/project/?tab=readme")
    result = asyncio.run(GithubScraper().execute([target]))[0]

    assert result.status == "succeeded"
    assert result.link_id == target.link_id
    assert result.data == github_repo_payload
    assert [str(request.url) for request in calls] == [
        "https://api.github.com/repos/alice/project",
        "https://raw.githubusercontent.com/alice/project/main/README.md",
        "https://api.github.com/repos/alice/project/languages",
    ]


@pytest.mark.parametrize("failure, expected_code", [
    (404, "RESOURCE_NOT_FOUND"), (403, "PROVIDER_UNAVAILABLE"),
    (429, "PROVIDER_UNAVAILABLE"), (500, "PROVIDER_UNAVAILABLE"),
    ("timeout", "PROVIDER_TIMEOUT"), ("network", "PROVIDER_UNAVAILABLE"),
    ("malformed", "INVALID_PROVIDER_RESPONSE"),
])
def test_failed_target_does_not_abort_successful_target(github_http, failure, expected_code, caplog):
    def handler(request):
        if "/missing" in request.url.path:
            if failure == "timeout":
                raise httpx.ReadTimeout("sensitive-test-value", request=request)
            if failure == "network":
                raise httpx.ConnectError("sensitive-test-value", request=request)
            if failure == "malformed":
                return httpx.Response(200, json={})
            return httpx.Response(failure, json={"message": "sensitive-test-value"})
        return profile_response(request)

    github_http(handler)
    targets = [ScrapeTarget(uuid4(), "https://github.com/missing"),
               ScrapeTarget(uuid4(), "https://github.com/alice")]
    results = asyncio.run(GithubScraper().execute(targets))

    assert [result.link_id for result in results] == [target.link_id for target in targets]
    assert results[0].status == "failed"
    assert results[0].error_code == expected_code
    assert results[0].data is None
    assert results[1].status == "succeeded"
    assert "sensitive-test-value" not in repr(results)
    assert "sensitive-test-value" not in caplog.text


@pytest.mark.parametrize("url", [
    "https://github.com/topics/python", "https://github.com.evil.com/alice",
    "https://linkedin.com/in/alice", "https://github.com/alice/repo/issues",
])
def test_invalid_targets_never_invoke_scraper(monkeypatch, url):
    scraper = GithubScraper()
    scrape = AsyncMock()
    monkeypatch.setattr(scraper, "scrape", scrape)
    target = ScrapeTarget(uuid4(), url)

    result = asyncio.run(scraper.execute([target]))[0]

    assert result.link_id == target.link_id
    assert result.error_code == "UNSUPPORTED_URL"
    scrape.assert_not_awaited()


@pytest.mark.parametrize("payload", [None, [], ["invalid"], [{}, {}]])
def test_invalid_scraper_response_is_controlled(monkeypatch, payload):
    scraper = GithubScraper()
    monkeypatch.setattr(scraper, "scrape", AsyncMock(return_value=payload))

    result = asyncio.run(scraper.execute([ScrapeTarget(uuid4(), "https://github.com/alice")]))[0]

    assert result.status == "failed"
    assert result.error_code == "INVALID_PROVIDER_RESPONSE"


def test_unexpected_errors_have_safe_diagnostics_and_do_not_abort(monkeypatch, caplog):
    scraper = GithubScraper()
    monkeypatch.setattr(scraper, "scrape", AsyncMock(side_effect=[
        RuntimeError("sensitive-test-token"), [{"profile": {"user": {"username": "alice"}}}],
    ]))
    targets = [ScrapeTarget(uuid4(), "https://github.com/bob"),
               ScrapeTarget(uuid4(), "https://github.com/alice")]

    results = asyncio.run(scraper.execute(targets))

    assert results[0].error_code == "PROVIDER_UNAVAILABLE"
    assert results[1].status == "succeeded"
    assert "RuntimeError" in caplog.text
    assert "execute:" in caplog.text
    assert "sensitive-test-token" not in caplog.text
    assert "sensitive-test-token" not in repr(results)


def test_legacy_scrape_interface_still_works(github_http, github_profile_payload):
    github_http(profile_response)

    assert asyncio.run(GithubScraper().scrape(["https://github.com/alice"])) == [github_profile_payload]


def test_scrape_builds_tasks_for_every_validated_url(monkeypatch):
    scraper = GithubScraper()
    scrape_link = AsyncMock(side_effect=[{"profile": {}}, {"mentioned_repo": {}}])
    monkeypatch.setattr(scraper, "_GithubScraper__scrape_link", scrape_link)

    results = asyncio.run(scraper.scrape([
        "https://WWW.GitHub.COM/Alice/?ref=x#top",
        "https://github.com/Alice/Project/",
    ]))

    assert results == [{"profile": {}}, {"mentioned_repo": {}}]
    assert [call.args[1] for call in scrape_link.await_args_list] == [
        "https://github.com/alice", "https://github.com/alice/project",
    ]
    first, second = scrape_link.await_args_list
    assert first.args[0] is second.args[0]
    assert first.args[2] is second.args[2]
    assert first.args[0].is_closed


@pytest.mark.parametrize("links", [[], ["https://github.com/alice", "https://example.com/bob"]])
def test_scrape_empty_or_invalid_batch_makes_no_requests(monkeypatch, links):
    def unexpected_client():
        raise AssertionError("HTTP client must not be constructed")

    monkeypatch.setattr("scraper.adapters.github_scraper.httpx.AsyncClient", unexpected_client)

    if links:
        with pytest.raises(ValueError, match="Unsupported GitHub resource URL"):
            asyncio.run(GithubScraper().scrape(links))
    else:
        assert asyncio.run(GithubScraper().scrape(links)) == []
