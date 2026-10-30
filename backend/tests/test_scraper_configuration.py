import asyncio
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import SecretStr, ValidationError

from core.config import Settings
from scraper.adapters.apify import apify_actor_runner
from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper
from scraper.exceptions import ApifyConfigurationError


@pytest.fixture(autouse=True)
def ignore_local_env_file(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)


def test_application_pdf_and_scraper_imports_have_no_external_side_effects(tmp_path):
    backend = str(Path(__file__).resolve().parents[1])
    script = """
import importlib
import os
import pkgutil
import sys
from unittest.mock import patch

from core.config import Settings

Settings.model_config['env_file'] = None
for name in ('APIFY_TOKEN', 'apify_token', 'DATABASE_URL', 'database_url'):
    os.environ.pop(name, None)

def forbid_pdf_reads(event, args):
    if event == 'open' and str(args[0]).lower().endswith('.pdf'):
        raise AssertionError('PDF file read during import')

sys.addaudithook(forbid_pdf_reads)
with (
    patch('pypdf.PdfReader', side_effect=AssertionError('PDF parsed during import')),
    patch('apify_client.ApifyClientAsync', side_effect=AssertionError('Apify initialized during import')),
    patch('httpx.AsyncClient', side_effect=AssertionError('HTTP client initialized during import')),
    patch('socket.socket.connect', side_effect=AssertionError('Network access during import')),
    patch('sqlalchemy.create_engine', side_effect=AssertionError('Engine created during import')),
):
    for package_name in ('pdf', 'scraper'):
        package = importlib.import_module(package_name)
        for module in pkgutil.walk_packages(package.__path__, package_name + '.'):
            importlib.import_module(module.name)
    importlib.import_module('main')
"""
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": backend},
        capture_output=True, text=True, timeout=20,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


def test_settings_load_apify_token_from_environment_and_mask_it(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test-token-from-environment")
    settings = Settings(database_url="sqlite://")

    assert settings.apify_token is not None
    assert settings.apify_token.get_secret_value() == "test-token-from-environment"
    assert "test-token-from-environment" not in repr(settings)
    assert "test-token-from-environment" not in repr(settings.model_dump())


def test_runner_construction_does_not_load_settings_or_create_client(monkeypatch):
    settings = Mock(side_effect=AssertionError("Settings loaded during construction"))
    client = Mock(side_effect=AssertionError("Client created during construction"))
    monkeypatch.setattr(apify_actor_runner, "get_settings", settings)
    monkeypatch.setattr(apify_actor_runner, "ApifyClientAsync", client)

    HarvestApiLinkedInScraper(ApifyActorRunner())

    settings.assert_not_called()
    client.assert_not_called()


@pytest.mark.parametrize("token", [None, "", "   "])
def test_missing_apify_token_fails_only_on_linkedin_request(monkeypatch, token):
    settings = Settings(
        database_url="sqlite://",
        apify_token=SecretStr(token) if token is not None else None,
    )
    monkeypatch.setattr(apify_actor_runner, "get_settings", Mock(return_value=settings))
    client = Mock()
    monkeypatch.setattr(apify_actor_runner, "ApifyClientAsync", client)
    scraper = HarvestApiLinkedInScraper(ApifyActorRunner())

    assert asyncio.run(scraper.scrape([])) == []
    with pytest.raises(ApifyConfigurationError, match="APIFY_TOKEN") as caught:
        asyncio.run(scraper.scrape(["https://www.linkedin.com/in/alice"]))

    assert caught.value.code == "APIFY_NOT_CONFIGURED"
    assert caught.value.status_code == 503
    client.assert_not_called()


def test_invalid_settings_raise_safe_apify_configuration_error(monkeypatch):
    failure = ValidationError.from_exception_data("Settings", [{
        "type": "missing", "loc": ("database_url",), "input": {},
    }])
    monkeypatch.setattr(apify_actor_runner, "get_settings", Mock(side_effect=failure))

    with pytest.raises(ApifyConfigurationError, match="APIFY_TOKEN"):
        asyncio.run(ApifyActorRunner().run("test-actor", {}))


@pytest.mark.parametrize("explicit_token", [False, True])
def test_linkedin_uses_configured_token_and_fetches_actor_dataset(
    monkeypatch, caplog, explicit_token,
):
    token = "test-only-apify-token"
    settings = Settings(
        database_url="sqlite://", apify_token=SecretStr(token),
    )
    settings_loader = Mock(return_value=settings)
    monkeypatch.setattr(apify_actor_runner, "get_settings", settings_loader)
    client = Mock()
    client.actor.return_value.call = AsyncMock(return_value={"status": "SUCCEEDED", "defaultDatasetId": "dataset-123"})
    client_factory = Mock(return_value=client)
    monkeypatch.setattr(apify_actor_runner, "ApifyClientAsync", client_factory)
    response = Mock()
    response.json.return_value = [{"name": "Alice"}]
    http_client = AsyncMock()
    http_client.__aenter__.return_value = http_client
    http_client.get.return_value = response
    monkeypatch.setattr(apify_actor_runner.httpx, "AsyncClient", Mock(return_value=http_client))
    scraper = HarvestApiLinkedInScraper(ApifyActorRunner(token if explicit_token else None))
    urls = ["https://www.linkedin.com/in/alice"]

    assert asyncio.run(scraper.scrape(urls)) == [{"name": "Alice"}]

    client_factory.assert_called_once_with(token, max_retries=0, timeout_secs=30)
    client.actor.assert_called_once_with(HarvestApiLinkedInScraper.ACTOR_NAME)
    client.actor.return_value.call.assert_awaited_once_with(run_input={
        "profileScraperMode": "Profile details no email ($4 per 1k)",
        "queries": urls,
    }, timeout_secs=300, wait_secs=300, logger=None)
    http_client.get.assert_awaited_once_with(
        "https://api.apify.com/v2/datasets/dataset-123/items",
        params={"format": "json"},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status.assert_called_once()
    if explicit_token:
        settings_loader.assert_not_called()
    else:
        settings_loader.assert_called_once()
    assert token not in caplog.text


@pytest.mark.parametrize("run_result", [None, {}])
def test_missing_actor_dataset_fails_before_fetching(monkeypatch, run_result):
    client = Mock()
    client.actor.return_value.call = AsyncMock(return_value=run_result)
    monkeypatch.setattr(apify_actor_runner, "ApifyClientAsync", Mock(return_value=client))
    http_client = Mock()
    monkeypatch.setattr(apify_actor_runner.httpx, "AsyncClient", http_client)

    with pytest.raises(RuntimeError, match="did not return a default dataset"):
        asyncio.run(ApifyActorRunner("test-only-token").run("test-actor", {}))

    http_client.assert_not_called()
