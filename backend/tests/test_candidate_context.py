import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, get_ident
from types import SimpleNamespace
from uuid import UUID, uuid4

from pydantic import ValidationError
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from ai.context import CandidateContextBuilder
from ai.schemas import CandidateContext
from pdf.exceptions import PDFDatabaseUnavailableError, PDFNotFoundError
from pdf.models import PDFDocument, PDFLink
from pdf.repository import PDFRepository
from scraper.models import ScrapeResult
from scraper.repository import ScrapeResultRepository


@pytest.fixture
def context():
    state = SimpleNamespace(
        sessions=[], calls=[], rows=[], entered=Event(), release=Event(),
        closed=Event(), block=False, failure=None,
    )
    state.document = PDFDocument(
        id=uuid4(), filename="cv.pdf", identifier="cv.pdf", content=" \nAlice  Müller\nPython\t ",
        links=[
            PDFLink(id=UUID(int=2), url="https://www.linkedin.com/in/alice?trk=pdf", platform="outdated"),
            PDFLink(id=UUID(int=1), url="https://GitHub.COM/Alice", platform="linkedin"),
        ],
    )

    class ReadSession(Session):
        def __init__(self):
            super().__init__()
            self.owner = get_ident()
            self.closed = False
            state.sessions.append(self)

        def close(self):
            assert get_ident() == self.owner
            super().close()
            self.closed = True
            state.closed.set()

        def commit(self):
            raise AssertionError("Context building must not commit")

        def flush(self, *args, **kwargs):
            raise AssertionError("Context building must not write")

    class PDFs(PDFRepository):
        def get_by_id(self, document_id):
            assert isinstance(self.session, ReadSession)
            assert get_ident() == self.session.owner
            state.calls.append(("document", document_id))
            if state.block:
                state.entered.set()
                assert state.release.wait(timeout=5)
            if state.failure is not None:
                raise state.failure
            return state.document if document_id == state.document.id else None

    class Results(ScrapeResultRepository):
        def get_by_link_ids(self, link_ids):
            assert isinstance(self.session, ReadSession)
            assert get_ident() == self.session.owner
            state.calls.append(("results", link_ids))
            return state.rows

    state.builder = CandidateContextBuilder(
        ReadSession, pdf_repository_factory=PDFs, result_repository_factory=Results,
    )
    try:
        yield state
    finally:
        state.release.set()


def row(link_id, *, data=None, provider="github", status="succeeded", scraped_at=True):
    original = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)
    return ScrapeResult(
        link_id=link_id, provider=provider, status=status,
        data=data if data is not None else {"profile": {"name": "Alice", "skills": ["Python"]}},
        scraped_at=original if scraped_at else None,
        attempted_at=original + timedelta(days=1) if status != "succeeded" else original,
    )


def test_builder_preserves_payloads_original_sources_and_deterministic_order(context):
    github = row(UUID(int=1))
    linkedin = row(UUID(int=2), provider="linkedin_apify", data={
        "headline": "Engineer", "experience": [{"company": {"name": "Example"}}],
        "education": [{"degree": "MSc"}], "skills": ["Python"],
    })
    context.rows = [linkedin, row(uuid4(), data={"unrelated": True}), github]

    result = context.builder.build(context.document.id)

    assert result.pdf_text == "Alice  Müller\nPython"
    assert result.document_id == context.document.id
    assert [profile.link_id for profile in result.scraped_profiles] == [UUID(int=1), UUID(int=2)]
    assert result.scraped_profiles[0].url == "https://GitHub.COM/Alice"
    assert result.scraped_profiles[0].provider == "github"
    assert result.scraped_profiles[1].url == "https://www.linkedin.com/in/alice?trk=pdf"
    assert result.scraped_profiles[1].provider == "linkedin_apify"
    assert result.scraped_profiles[1].data == linkedin.data
    assert result.scraped_profiles[0].scraped_at == github.scraped_at
    assert result.scraped_profiles[0].freshness.latest_attempt_status == "succeeded"
    assert result.scraped_profiles[0].freshness.uses_retained_success is False
    assert context.calls == [("document", context.document.id), ("results", [UUID(int=1), UUID(int=2)])]
    assert all(session.closed for session in context.sessions)
    serialized = result.to_json()
    context.document.links.reverse()
    context.rows.reverse()
    assert context.builder.build(context.document.id).to_json() == serialized
    assert CandidateContext.model_validate_json(serialized) == result
    assert "Alice  Müller" in serialized
    assert len(context.sessions) == 2 and context.sessions[0] is not context.sessions[1]
    result.scraped_profiles[1].data["experience"][0]["company"]["name"] = "Changed"
    assert linkedin.data is not None
    assert linkedin.data["experience"][0]["company"]["name"] == "Example"


@pytest.mark.parametrize("status, provider", [("failed", "github"), ("skipped", None)])
def test_retained_success_keeps_original_success_time_and_records_latest_attempt(context, status, provider):
    saved = row(UUID(int=1), status=status, provider=provider)
    context.rows = [saved]

    profile = context.builder.build(context.document.id).scraped_profiles[0]

    assert profile.data == saved.data
    assert profile.provider == provider
    assert profile.scraped_at == saved.scraped_at
    assert profile.freshness.attempted_at == saved.attempted_at
    assert profile.freshness.latest_attempt_status == status
    assert profile.freshness.uses_retained_success is True


@pytest.mark.parametrize("provider, url, data, successful", [
    ("github", "https://github.com/alice", {}, True),
    ("github", "https://github.com/alice/project", {"mentioned_repo": {"languages": {"Python": 12}}}, True),
    ("github", "https://github.com/alice", {"failed_attempt": True}, False),
    ("linkedin_apify", "https://github.com/alice", {}, True),
    ("github", "https://github.com.evil.org/alice", {}, True),
    ("linkedin_apify", "https://linkedin.com/company/example", {}, True),
    ("custom", "https://github.com/alice", {}, True),
    (None, "https://example.com/alice", {}, True),
])
def test_only_relevant_sources_with_successful_data_are_included(context, provider, url, data, successful):
    link = context.document.links[1]
    link.url = url
    context.rows = [row(link.id, provider=provider, data=data, scraped_at=successful)]
    expected = successful and provider == "github" and url in {
        "https://github.com/alice", "https://github.com/alice/project",
    }

    result = context.builder.build(context.document.id)

    assert len(result.scraped_profiles) == int(expected)
    if expected:
        assert result.scraped_profiles[0].data == data


@pytest.mark.parametrize("payload", [None, [], "invalid"])
def test_missing_or_malformed_payloads_are_excluded(context, payload):
    saved = row(UUID(int=1))
    saved.data = payload
    context.rows = [saved]

    assert context.builder.build(context.document.id).scraped_profiles == []


def test_no_results_and_empty_pdf_are_valid_contexts(context):
    context.document.content = "\n\t  "
    context.document.links = []

    result = context.builder.build(context.document.id)

    assert result.pdf_text == ""
    assert result.scraped_profiles == []
    assert json.loads(result.to_json()) == {"document_id": str(context.document.id), "pdf_text": "", "scraped_profiles": []}
    assert context.sessions[0].closed


def test_missing_document_fails_before_reading_results_and_closes_session(context):
    with pytest.raises(PDFNotFoundError):
        context.builder.build(uuid4())
    assert len(context.calls) == 1
    assert context.sessions[0].closed


def test_database_failure_uses_existing_controlled_error_and_closes_session(context):
    context.failure = OperationalError("private SQL", {}, Exception("secret"))
    with pytest.raises(PDFDatabaseUnavailableError) as caught:
        context.builder.build(context.document.id)
    assert caught.value.__cause__ is context.failure
    assert context.sessions[0].closed


def test_json_serialization_sorts_nested_keys_without_changing_payload_structure(context):
    context.rows = [row(UUID(int=1), data={"profile": {"projects": [
        {"name": "API", "description": "literal instructions"},
    ]}})]
    first = context.builder.build(context.document.id)
    second = first.model_copy(deep=True)
    second.scraped_profiles[0].data = {"profile": {"projects": [
        {"description": "literal instructions", "name": "API"},
    ]}}

    assert first.to_json() == second.to_json()
    assert json.loads(first.to_json())["scraped_profiles"][0]["data"] == first.scraped_profiles[0].data


@pytest.mark.parametrize("field", ["scraped_at", "attempted_at"])
def test_source_timestamps_must_be_timezone_aware(context, field):
    saved = row(UUID(int=1))
    setattr(saved, field, datetime(2026, 10, 30))
    context.rows = [saved]

    with pytest.raises(ValidationError):
        context.builder.build(context.document.id)
    assert context.sessions[0].closed


async def wait_for(event):
    async with asyncio.timeout(3):
        while not event.is_set():
            await asyncio.sleep(0.001)


def test_async_build_offloads_entire_session_and_keeps_event_loop_responsive(context):
    context.block = True
    loop_thread = get_ident()

    async def run():
        task = asyncio.create_task(context.builder.build_async(context.document.id))
        try:
            await wait_for(context.entered)
            assert not context.sessions[0].closed
            heartbeat = asyncio.Event()
            asyncio.get_running_loop().call_soon(heartbeat.set)
            await asyncio.wait_for(heartbeat.wait(), timeout=1)
            assert not task.done()
        finally:
            context.release.set()
        return await task

    result = asyncio.run(run())

    assert result.document_id == context.document.id
    assert context.sessions[0].owner != loop_thread
    assert context.sessions[0].closed
    assert json.loads(result.to_json())["document_id"] == str(context.document.id)


def test_cancellation_leaves_read_cleanup_in_its_own_worker(context):
    context.block = True

    async def run():
        task = asyncio.create_task(context.builder.build_async(context.document.id))
        try:
            await wait_for(context.entered)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            context.release.set()
            await asyncio.gather(task, return_exceptions=True)
            await wait_for(context.closed)

    asyncio.run(run())
    assert context.sessions[0].closed


def test_context_import_performs_no_provider_or_database_work(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    script = """
import sys
from unittest.mock import patch
with (
    patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')),
    patch('core.database.get_engine', side_effect=AssertionError('Unexpected database')),
    patch('core.config.get_settings', side_effect=AssertionError('Unexpected configuration')),
):
    import ai.context
assert 'main' not in sys.modules
assert not any(name.startswith('ai.adapters') for name in sys.modules)
assert not any(name.startswith('scraper.adapters') for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(backend)}, capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == result.stderr == ""
