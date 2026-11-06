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
            "language": "Python", "topics": ["api"], "size": 10,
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
    assert sorted(str(request.url.copy_with(query=None)) for request in calls) == sorted([
        "https://api.github.com/users/alice", "https://api.github.com/users/alice/repos",
    ])
    repo_request = next(request for request in calls if request.url.path.endswith("/repos"))
    assert dict(repo_request.url.params) == {
        "per_page": "100", "page": "1", "sort": "pushed", "direction": "desc",
    }
    assert all(value == 15.0 for request in calls for value in request.extensions["timeout"].values())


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
    assert str(calls[0].url) == "https://api.github.com/repos/alice/project"
    assert sorted(str(request.url) for request in calls) == sorted([
        "https://api.github.com/repos/alice/project",
        "https://raw.githubusercontent.com/alice/project/main/README.md",
        "https://api.github.com/repos/alice/project/languages",
    ])


def test_equivalent_profile_targets_execute_once_and_keep_all_link_ids(
    github_http, github_profile_payload,
):
    calls = github_http(profile_response)
    targets = [ScrapeTarget(uuid4(), url) for url in [
        "https://www.github.com/Alice", "https://github.com/alice/",
        "http://github.com/alice?ref=cv#top", "https://github.com:443/%61lice",
    ]]

    outcomes = asyncio.run(GithubScraper().execute(targets))

    assert [outcome.link_id for outcome in outcomes] == [target.link_id for target in targets]
    assert all(outcome.status == "succeeded" and outcome.data == github_profile_payload
               for outcome in outcomes)
    assert len(calls) == 2
    assert sorted(request.url.path for request in calls) == ["/users/alice", "/users/alice/repos"]


def test_equivalent_repositories_share_execution_but_profiles_remain_independent(monkeypatch):
    scraper = GithubScraper()
    scrape = AsyncMock(side_effect=[[{"mentioned_repo": {"languages": {"Python": 123}}}],
                                   [{"profile": {"user": {"username": "alice"}}}]])
    monkeypatch.setattr(scraper, "scrape", scrape)
    targets = [ScrapeTarget(uuid4(), url) for url in [
        "https://github.com/Alice/Project", "https://github.com/alice",
        "https://www.github.com/alice/project/?ref=cv#readme",
    ]]

    outcomes = asyncio.run(scraper.execute(targets))

    assert [outcome.link_id for outcome in outcomes] == [target.link_id for target in targets]
    assert outcomes[0].data == outcomes[2].data == {"mentioned_repo": {"languages": {"Python": 123}}}
    assert outcomes[1].data == {"profile": {"user": {"username": "alice"}}}
    assert [call.args for call in scrape.await_args_list] == [
        (["https://github.com/alice/project"],), (["https://github.com/alice"],),
    ]


@pytest.mark.parametrize("failure, code", [
    (httpx.ReadTimeout("private-error"), "PROVIDER_TIMEOUT"),
    ([{"error": "private-error"}], "INVALID_PROVIDER_RESPONSE"),
])
def test_equivalent_failed_targets_share_failure_without_aborting_other_resources(
    monkeypatch, failure, code,
):
    scraper = GithubScraper()
    scrape = AsyncMock(side_effect=[failure, [{"profile": {}}]])
    monkeypatch.setattr(scraper, "scrape", scrape)
    targets = [ScrapeTarget(uuid4(), url) for url in [
        "https://github.com/missing", "https://www.github.com/Missing/?ref=cv",
        "https://github.com/alice",
    ]]

    outcomes = asyncio.run(scraper.execute(targets))

    assert [outcome.link_id for outcome in outcomes] == [target.link_id for target in targets]
    assert [outcome.error_code for outcome in outcomes] == [code, code, None]
    assert outcomes[2].status == "succeeded"
    assert scrape.await_count == 2
    assert "private-error" not in repr(outcomes)


def test_execution_deduplication_does_not_cache_across_batches(monkeypatch):
    scraper = GithubScraper()
    scrape = AsyncMock(side_effect=[httpx.ReadTimeout("private-error"), [{"profile": {}}]])
    monkeypatch.setattr(scraper, "scrape", scrape)
    target = ScrapeTarget(uuid4(), "https://github.com/alice")

    assert asyncio.run(scraper.execute([target]))[0].status == "failed"
    assert asyncio.run(scraper.execute([target]))[0].status == "succeeded"
    assert scrape.await_count == 2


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


@pytest.mark.parametrize("payload", [
    None, [], ["invalid"], [{}, {}],
    [{"url": "https://github.com/alice", "error": "sensitive-test-value"}],
    [{"errors": {"profile": "sensitive-test-value"}}],
])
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


@pytest.mark.parametrize("limit", [None, 2])
def test_profile_filters_empty_repos_paginates_and_respects_limit(github_http, limit):
    def repo(name, size):
        return {"name": name, "size": size, "description": "Example",
                "stargazers_count": 3, "language": "Python", "topics": ["api"]}

    def handler(request):
        if not request.url.path.endswith("/repos"):
            return profile_response(request)
        if request.url.params["page"] == "1":
            payload = [repo(f"empty-{index}", 0) for index in range(99)] + [repo("first", 1)]
        else:
            payload = [repo(f"next-{index}", 1) for index in range(20)]
        return httpx.Response(200, json=payload)

    calls = github_http(handler)
    scraper = GithubScraper() if limit is None else GithubScraper(max_repos_per_profile=limit)
    result = asyncio.run(scraper.execute([ScrapeTarget(uuid4(), "https://github.com/alice")]))[0]

    assert result.status == "succeeded"
    assert result.data is not None
    repositories = result.data["profile"]["repos"]
    expected_limit = 10 if limit is None else limit
    assert [repo["name"] for repo in repositories] == ["first"] + [
        f"next-{index}" for index in range(expected_limit - 1)
    ]
    assert all(repo["description"] == "Example" and "descrition" not in repo for repo in repositories)
    pages = [request.url.params["page"] for request in calls if request.url.path.endswith("/repos")]
    assert pages == ["1", "2"]


@pytest.mark.parametrize("url, failing_path, failure, expected_code", [
    ("https://github.com/alice", "/users/alice/repos", "timeout", "PROVIDER_TIMEOUT"),
    ("https://github.com/alice/project", "/repos/alice/project", 404, "RESOURCE_NOT_FOUND"),
    ("https://github.com/alice/project", "/repos/alice/project/languages", 500, "PROVIDER_UNAVAILABLE"),
    ("https://github.com/alice/project", "/alice/project/main/README.md", 404, "RESOURCE_NOT_FOUND"),
    ("https://github.com/alice/project", "/alice/project/main/README.md", "timeout", "PROVIDER_TIMEOUT"),
])
def test_subrequest_failure_never_becomes_successful_payload(
    github_http, url, failing_path, failure, expected_code, caplog,
):
    def handler(request):
        if request.url.path == failing_path:
            if failure == "timeout":
                raise httpx.ReadTimeout("sensitive-test-value", request=request)
            return httpx.Response(failure, json={"message": "sensitive-test-value"})
        if request.url.host == "raw.githubusercontent.com":
            return httpx.Response(200, text="# Project")
        if request.url.path.endswith("/languages"):
            return httpx.Response(200, json={"Python": 1234})
        if request.url.path == "/repos/alice/project":
            return httpx.Response(200, json={"default_branch": "main", "topics": ["api"]})
        return profile_response(request)

    github_http(handler)
    target = ScrapeTarget(uuid4(), url)
    outcome = asyncio.run(GithubScraper().execute([target]))[0]

    assert outcome.link_id == target.link_id
    assert outcome.status == "failed"
    assert outcome.error_code == expected_code
    assert outcome.data is None
    assert "sensitive-test-value" not in repr(outcome)
    assert "sensitive-test-value" not in caplog.text


@pytest.mark.parametrize("payload", [{}, "invalid", [None]])
def test_malformed_repository_list_is_a_controlled_failure(github_http, payload):
    def handler(request):
        if request.url.path.endswith("/repos"):
            return httpx.Response(200, json=payload)
        return profile_response(request)

    github_http(handler)
    outcome = asyncio.run(GithubScraper().execute([ScrapeTarget(uuid4(), "https://github.com/alice")]))[0]

    assert outcome.status == "failed"
    assert outcome.error_code == "INVALID_PROVIDER_RESPONSE"
    assert outcome.data is None


def test_repository_requests_respect_configured_concurrency(github_http):
    active = 0
    peak = 0

    async def handler(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0)
            if request.url.host == "raw.githubusercontent.com":
                return httpx.Response(200, text="# Project")
            if request.url.path.endswith("/languages"):
                return httpx.Response(200, json={"Python": 1234})
            return httpx.Response(200, json={"default_branch": "main", "topics": []})
        finally:
            active -= 1

    github_http(handler)
    results = asyncio.run(GithubScraper(max_concurrency=2).scrape([
        "https://github.com/alice/first", "https://github.com/alice/second",
        "https://github.com/alice/third",
    ]))

    assert len(results) == 3
    assert peak == 2
    assert active == 0


@pytest.mark.parametrize("failure, expected_code", [(404, "RESOURCE_NOT_FOUND"),
                                                   ("timeout", "PROVIDER_TIMEOUT")])
def test_real_adapter_failed_refresh_preserves_persisted_success(
    github_http, migrated_postgres_engine, saved_pdf, github_profile_payload, failure, expected_code,
):
    from sqlalchemy.orm import Session

    from scraper.models import ScrapeResult
    from scraper.provider_registry import ProviderRegistry
    from scraper.service import ScrapeDocumentService

    failing = False

    def handler(request):
        if failing:
            if failure == "timeout":
                raise httpx.ReadTimeout("sensitive-test-value", request=request)
            return httpx.Response(failure, json={"message": "sensitive-test-value"})
        return profile_response(request)

    calls = github_http(handler)
    registry = ProviderRegistry(github=GithubScraper())

    def new_service():
        return ScrapeDocumentService(lambda: Session(migrated_postgres_engine), registry)

    selected = [saved_pdf.link_ids[0]]
    first = asyncio.run(new_service().scrape_document(saved_pdf.document_id, selected)).results[0]
    assert first.status == "succeeded"
    assert first.data == github_profile_payload

    failing = True
    refreshed = asyncio.run(new_service().scrape_document(
        saved_pdf.document_id, selected, refresh=True,
    )).results[0]

    assert refreshed.status == "failed"
    assert refreshed.error is not None and refreshed.error.code == expected_code
    assert refreshed.data == first.data
    assert refreshed.scraped_at == first.scraped_at
    assert refreshed.attempted_at != first.attempted_at
    assert "sensitive-test-value" not in refreshed.model_dump_json()
    requests_before_cache = len(calls)
    assert asyncio.run(new_service().scrape_document(saved_pdf.document_id, selected)).results == [refreshed]
    assert len(calls) == requests_before_cache

    with Session(migrated_postgres_engine) as session:
        row = session.get(ScrapeResult, selected[0])
        assert row is not None
        assert row.status == "failed"
        assert row.data == first.data
        assert row.scraped_at == first.scraped_at
        assert row.error_code == expected_code
