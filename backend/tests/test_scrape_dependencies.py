import asyncio
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from pydantic import SecretStr
import pytest

from core.config import Settings
from scraper import dependencies
from scraper.adapters.apify import apify_actor_runner
from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.github_scraper import GithubScraper
from scraper.scraper import ScrapeTarget
from scraper.service import ScrapeDocumentService


def test_session_factory_is_lazy_and_uses_existing_sessionmaker(monkeypatch):
    engine = object()
    getter = Mock(return_value=engine)
    maker = Mock(side_effect=[object(), object()])
    monkeypatch.setattr(dependencies, "get_engine", getter)
    monkeypatch.setattr(dependencies, "SessionLocal", maker)

    factory = dependencies.get_scrape_session_factory()
    getter.assert_not_called()
    maker.assert_not_called()
    first, second = factory(), factory()

    assert first is not second
    assert maker.call_count == 2
    assert all(call.kwargs == {"bind": engine} for call in maker.call_args_list)


def test_dependency_construction_does_not_load_credentials_open_sessions_or_connect(monkeypatch):
    settings = Mock(side_effect=AssertionError("Unexpected settings load"))
    monkeypatch.setattr(apify_actor_runner, "get_settings", settings)
    sessions = Mock(side_effect=AssertionError("Unexpected session"))

    with (
        patch.object(apify_actor_runner, "ApifyClientAsync", side_effect=AssertionError("Unexpected SDK")),
        patch("httpx.AsyncClient", side_effect=AssertionError("Unexpected HTTP client")),
        patch.object(dependencies, "get_engine", side_effect=AssertionError("Unexpected engine")),
    ):
        github = dependencies.get_github_scraper()
        runner = dependencies.get_apify_actor_runner()
        linkedin = dependencies.get_linkedin_scraper(runner)
        registry = dependencies.get_provider_registry(github, linkedin)
        service = dependencies.get_scrape_document_service(sessions, registry)

    assert isinstance(github, GithubScraper)
    assert isinstance(runner, ApifyActorRunner)
    assert isinstance(service, ScrapeDocumentService)
    assert registry.resolve(registry.classify("https://github.com/alice")) is github
    assert registry.resolve(registry.classify("https://linkedin.com/in/alice")) is linkedin
    sessions.assert_not_called()
    settings.assert_not_called()


@pytest.mark.parametrize("token, expected", [(None, "failed"), ("test-only-token", "succeeded")])
def test_dependency_created_linkedin_adapter_reads_existing_settings_on_execution(monkeypatch, token, expected):
    settings = Settings(
        database_url="sqlite://", apify_token=SecretStr(token) if token is not None else None,
    )
    loader = Mock(return_value=settings)
    monkeypatch.setattr(apify_actor_runner, "get_settings", loader)
    sdk = Mock()
    sdk.actor.return_value.call = AsyncMock(return_value={
        "status": "SUCCEEDED", "defaultDatasetId": "test-dataset",
    })
    sdk_factory = Mock(return_value=sdk)
    monkeypatch.setattr(apify_actor_runner, "ApifyClientAsync", sdk_factory)
    http = AsyncMock()
    http.__aenter__.return_value = http
    response = Mock()
    response.json.return_value = [{"linkedinUrl": "https://linkedin.com/in/alice", "headline": "Engineer"}]
    http.get.return_value = response
    monkeypatch.setattr(apify_actor_runner.httpx, "AsyncClient", Mock(return_value=http))
    runner = dependencies.get_apify_actor_runner()
    provider = dependencies.get_linkedin_scraper(runner)
    loader.assert_not_called()

    result = asyncio.run(provider.execute([ScrapeTarget(uuid4(), "https://linkedin.com/in/alice")]))[0]

    assert result.status == expected
    loader.assert_called_once()
    if token is None:
        assert result.error_code == "MISSING_CREDENTIALS"
        sdk_factory.assert_not_called()
        http.get.assert_not_awaited()
    else:
        sdk_factory.assert_called_once_with(token, max_retries=0, timeout_secs=30)
        assert result.data is not None
        assert result.data["headline"] == "Engineer"
