import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest

from scraper.adapters.apify import apify_actor_runner
from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper
from scraper.scraper import ScrapeTarget


@pytest.fixture
def runner_io(monkeypatch):
    original_client = httpx.AsyncClient

    def install(run, body=None, http_status=200, http_failure=None, actor_failure=None):
        client = Mock()
        client.actor.return_value.call = AsyncMock(return_value=run, side_effect=actor_failure)
        factory = Mock(return_value=client)
        monkeypatch.setattr(apify_actor_runner, "ApifyClientAsync", factory)
        requests = []

        def handler(request):
            requests.append(request)
            if http_failure is not None:
                raise http_failure
            return httpx.Response(http_status, json=body)

        monkeypatch.setattr(apify_actor_runner.httpx, "AsyncClient", lambda **kwargs:
            original_client(transport=httpx.MockTransport(handler), **kwargs))

        return SimpleNamespace(client=client, factory=factory, requests=requests)

    return install


def test_async_sdk_and_dataset_api_preserve_full_payload(runner_io, linkedin_payload):
    profile = {**linkedin_payload, "linkedinUrl": "https://linkedin.com/in/alice",
               "headline": "Engineer", "about": "Complete summary", "location": {"city": "Berlin"}}
    io = runner_io({"status": "SUCCEEDED", "defaultDatasetId": "dataset-123"}, body=[profile])
    target = ScrapeTarget(uuid4(), "https://www.linkedin.com/in/alice")

    result = asyncio.run(HarvestApiLinkedInScraper(ApifyActorRunner("test-only-token")).execute([target]))[0]

    assert result.status == "succeeded"
    assert result.link_id == target.link_id
    assert result.data == profile
    io.factory.assert_called_once_with("test-only-token", max_retries=0, timeout_secs=30)
    io.client.actor.assert_called_once_with("harvestapi/linkedin-profile-scraper")
    io.client.actor.return_value.call.assert_awaited_once_with(
        run_input={"profileScraperMode": "Profile details no email ($4 per 1k)",
                   "queries": ["https://www.linkedin.com/in/alice"]},
        timeout_secs=300, wait_secs=300, logger=None,
    )
    assert len(io.requests) == 1
    assert str(io.requests[0].url) == "https://api.apify.com/v2/datasets/dataset-123/items?format=json"
    assert io.requests[0].headers["Authorization"] == "Bearer test-only-token"


@pytest.mark.parametrize("run, expected", [
    (None, "INVALID_PROVIDER_RESPONSE"), ({}, "INVALID_PROVIDER_RESPONSE"),
    ([], "INVALID_PROVIDER_RESPONSE"),
    ({"status": "FAILED"}, "PROVIDER_UNAVAILABLE"),
    ({"status": "ABORTED"}, "PROVIDER_UNAVAILABLE"),
    ({"status": "TIMED-OUT"}, "PROVIDER_TIMEOUT"),
    ({"status": "RUNNING", "defaultDatasetId": "id"}, "PROVIDER_TIMEOUT"),
    ({"status": "SUCCEEDED"}, "INVALID_PROVIDER_RESPONSE"),
    ({"defaultDatasetId": "id"}, "INVALID_PROVIDER_RESPONSE"),
    ({"status": "SUCCEEDED", "defaultDatasetId": "../../evil"}, "INVALID_PROVIDER_RESPONSE"),
    ({"status": "SUCCEEDED", "defaultDatasetId": "id?token=sensitive"}, "INVALID_PROVIDER_RESPONSE"),
    ({"status": "SUCCEEDED", "defaultDatasetId": 12}, "INVALID_PROVIDER_RESPONSE"),
])
def test_actor_states_and_invalid_dataset_ids_do_not_fetch_dataset(runner_io, run, expected):
    io = runner_io(run)

    result = asyncio.run(HarvestApiLinkedInScraper(ApifyActorRunner("test-only-token")).execute([
        ScrapeTarget(uuid4(), "https://linkedin.com/in/alice"),
    ]))[0]

    assert result.error_code == expected
    assert io.requests == []


@pytest.mark.parametrize("kind, expected", [
    ("actor_timeout", "PROVIDER_TIMEOUT"), ("actor_error", "PROVIDER_UNAVAILABLE"),
    ("dataset_timeout", "PROVIDER_TIMEOUT"), ("dataset_network", "PROVIDER_UNAVAILABLE"),
    ("dataset_http", "PROVIDER_UNAVAILABLE"), ("dataset_shape", "INVALID_PROVIDER_RESPONSE"),
])
def test_actor_and_dataset_failures_never_expose_sensitive_errors(runner_io, kind, expected, caplog):
    options = {}
    if kind == "actor_timeout":
        options["actor_failure"] = TimeoutError("test-sensitive-token")
    elif kind == "actor_error":
        options["actor_failure"] = RuntimeError("test-sensitive-token")
    elif kind == "dataset_timeout":
        options["http_failure"] = httpx.ReadTimeout("test-sensitive-token")
    elif kind == "dataset_network":
        options["http_failure"] = httpx.ConnectError("test-sensitive-token")
    elif kind == "dataset_http":
        options["http_status"] = 503
    else:
        options["body"] = {"error": "test-sensitive-token"}
    io = runner_io({"status": "SUCCEEDED", "defaultDatasetId": "dataset"}, **options)

    result = asyncio.run(HarvestApiLinkedInScraper(ApifyActorRunner("test-sensitive-token")).execute([
        ScrapeTarget(uuid4(), "https://linkedin.com/in/alice"),
    ]))[0]

    assert result.error_code == expected
    assert result.data is None
    assert "test-sensitive-token" not in repr(result)
    assert "test-sensitive-token" not in caplog.text
    io.client.actor.return_value.call.assert_awaited_once()


def test_actor_wait_is_bounded_and_cancellation_propagates(runner_io, monkeypatch):
    io = runner_io({"status": "SUCCEEDED", "defaultDatasetId": "id"})
    runner = ApifyActorRunner("test-only-token")
    monkeypatch.setattr(runner, "ACTOR_TIMEOUT_SECONDS", 0)
    monkeypatch.setattr(runner, "HTTP_TIMEOUT_SECONDS", 0)

    async def wait_forever(**kwargs):
        await asyncio.Event().wait()

    io.client.actor.return_value.call.side_effect = wait_forever
    result = asyncio.run(HarvestApiLinkedInScraper(runner).execute([
        ScrapeTarget(uuid4(), "https://linkedin.com/in/alice"),
    ]))[0]

    assert result.error_code == "PROVIDER_TIMEOUT"
    assert io.requests == []

    io.client.actor.return_value.call.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(HarvestApiLinkedInScraper(ApifyActorRunner("test-only-token")).execute([
            ScrapeTarget(uuid4(), "https://linkedin.com/in/alice"),
        ]))
