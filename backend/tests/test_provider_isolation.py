import os
from pathlib import Path
import subprocess
import sys


def test_provider_execution_needs_no_application_session_or_repository(tmp_path):
    backend = str(Path(__file__).resolve().parents[1])
    script = """
import asyncio
import sys
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4
from scraper.adapters.github_scraper import GithubScraper
from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper
from scraper.scraper import ScrapeTarget

github = GithubScraper()
github.scrape = AsyncMock(return_value=[{'profile': {'user': {'username': 'alice'}}}])
runner = Mock(spec=ApifyActorRunner)
runner.run = AsyncMock(side_effect=RuntimeError('sensitive-test-value'))
linkedin = HarvestApiLinkedInScraper(runner)
github_target = ScrapeTarget(uuid4(), 'https://github.com/alice')
linkedin_target = ScrapeTarget(uuid4(), 'https://linkedin.com/in/bob')

async def execute():
    batches = await asyncio.gather(linkedin.execute([linkedin_target]), github.execute([github_target]))
    assert batches[0][0].link_id == linkedin_target.link_id
    assert batches[0][0].status == 'failed'
    assert batches[1][0].link_id == github_target.link_id
    assert batches[1][0].status == 'succeeded'
    assert 'sensitive-test-value' not in repr(batches)

with patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')):
    asyncio.run(execute())

assert 'main' not in sys.modules
assert 'core.database' not in sys.modules
assert 'scraper.repository' not in sys.modules
assert 'sqlalchemy.orm' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": backend}, capture_output=True, text=True, timeout=20,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert "RuntimeError" in result.stderr
    assert "sensitive-test-value" not in result.stderr
