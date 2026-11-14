import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from threading import get_ident
from types import SimpleNamespace
from typing import Literal
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from pdf.exceptions import PDFDatabaseUnavailableError, PDFNotFoundError, PDFPersistenceError
from pdf.models import PDFDocument, PDFLink
from scraper.exceptions import InvalidLinkSelectionError
from scraper.models import ScrapeResult
from scraper.provider_registry import ProviderRegistry
from scraper.repository import ScrapeResultRepository
from scraper.scraper import ProviderOutcome, ScrapeProvider
from scraper.service import ScrapeDocumentService


@pytest.fixture
def context(migrated_postgres_engine, saved_pdf):
    state = SimpleNamespace(
        engine=migrated_postgres_engine, saved=saved_pdf, sessions=[], active=set(),
        commits=0, rollbacks=0, failures={}, payloads={}, on_execute=None,
    )

    class TrackingSession(Session):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.owner_thread = get_ident()

        def __enter__(self):
            assert get_ident() == self.owner_thread
            state.active.add(id(self))
            return super().__enter__()

        def scalars(self, *args, **kwargs):
            assert get_ident() == self.owner_thread
            return super().scalars(*args, **kwargs)

        def close(self):
            assert get_ident() == self.owner_thread
            state.active.discard(id(self))
            super().close()

        def commit(self):
            assert get_ident() == self.owner_thread
            state.commits += 1
            super().commit()

        def rollback(self):
            assert get_ident() == self.owner_thread
            state.rollbacks += 1
            super().rollback()

    def session_factory():
        session = TrackingSession(bind=state.engine, autoflush=False)
        state.sessions.append(session)
        return session

    def execute(provider):
        async def run(targets):
            assert not state.active
            assert all(not session.in_transaction() for session in state.sessions)
            assert getattr(state.engine.pool, "checkedout")() == 0
            await asyncio.sleep(0)
            assert not state.active
            if state.on_execute is not None:
                state.on_execute(provider, targets)
            if provider in state.failures:
                raise state.failures[provider]
            return [ProviderOutcome(
                target.link_id, provider, "succeeded",
                deepcopy(state.payloads.get(provider, {"url": target.url})),
            ) for target in reversed(targets)]
        return run

    state.github, state.linkedin = Mock(spec=ScrapeProvider), Mock(spec=ScrapeProvider)
    state.github.execute = AsyncMock(side_effect=execute("github"))
    state.linkedin.execute = AsyncMock(side_effect=execute("linkedin_apify"))
    state.registry = ProviderRegistry(github=state.github, linkedin_apify=state.linkedin)
    state.new_service = lambda: ScrapeDocumentService(session_factory, state.registry)
    state.service = state.new_service()
    state.session_type = TrackingSession

    return state


def save(
    context, link_id, *, status: Literal["succeeded", "failed", "skipped"] = "succeeded",
    data=None, error_code=None, attempted_at=None,
):
    with Session(context.engine) as session:
        ScrapeResultRepository(session).upsert_result(
            link_id, provider=None if status == "skipped" else "github", status=status,
            data=data, error_code=error_code, attempted_at=attempted_at,
        )
        session.commit()


def read(context, link_id):
    with Session(context.engine) as session:
        result = session.get(ScrapeResult, link_id)
        assert result is not None

        return result


def count_results(context):
    with Session(context.engine) as session:
        return session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult))


def test_mixed_results_persist_with_separate_read_and_write_sessions(context):
    response = asyncio.run(context.service.scrape_document(context.saved.document_id))
    by_id = {result.link_id: result for result in response.results}
    github_id, linkedin_id, unsupported_id = context.saved.link_ids

    assert by_id[github_id].status == by_id[linkedin_id].status == "succeeded"
    assert by_id[unsupported_id].status == "skipped"
    assert by_id[unsupported_id].supported is False
    assert read(context, github_id).provider == "github"
    assert read(context, linkedin_id).provider == "linkedin_apify"
    assert read(context, unsupported_id).provider is None
    assert count_results(context) == 3
    assert len(context.sessions) == 2
    assert context.sessions[0] is not context.sessions[1]
    assert context.commits == 1
    assert context.rollbacks == 0
    assert not context.active
    context.github.execute.assert_awaited_once()
    context.linkedin.execute.assert_awaited_once()


@pytest.mark.parametrize("invalid", ["empty", "unknown", "foreign"])
def test_invalid_selection_preserves_preexisting_results(context, invalid):
    github_id = context.saved.link_ids[0]
    save(context, github_id, data={"previous": True})
    previous = read(context, github_id)
    invalid_id = uuid4()
    if invalid == "foreign":
        with Session(context.engine) as session:
            other = PDFDocument(filename="other.pdf", identifier="other.pdf", content="", links=[
                PDFLink(id=invalid_id, platform="github", url="https://github.com/other"),
            ])
            session.add(other)
            session.commit()
    selection = [] if invalid == "empty" else [github_id, invalid_id]

    with pytest.raises(InvalidLinkSelectionError):
        asyncio.run(context.service.scrape_document(context.saved.document_id, selection))

    current = read(context, github_id)
    assert current.data == previous.data
    assert current.attempted_at == previous.attempted_at
    assert count_results(context) == 1
    assert context.commits == 0
    assert len(context.sessions) == 1
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()


@pytest.mark.parametrize("operation", ["scrape_document", "get_document_results"])
def test_missing_document_uses_existing_not_found_error(context, operation):
    with pytest.raises(PDFNotFoundError):
        asyncio.run(getattr(context.service, operation)(uuid4()))

    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()
    assert context.commits == 0
    assert count_results(context) == 0


@pytest.mark.parametrize("payload", [{}, {"profile": {"name": "Alice"}}])
@pytest.mark.parametrize("latest_status", ["succeeded", "failed", "skipped"])
def test_cached_payload_preserves_latest_state_without_writes(context, payload, latest_status):
    link_id = context.saved.link_ids[0]
    successful_at = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)
    save(context, link_id, data=payload, attempted_at=successful_at)
    if latest_status != "succeeded":
        save(context, link_id, status=latest_status, error_code="PROVIDER_TIMEOUT",
             attempted_at=successful_at + timedelta(minutes=1))
    previous = read(context, link_id)

    response = asyncio.run(context.service.scrape_document(context.saved.document_id, [link_id]))

    result = response.results[0]
    assert result.status == previous.status
    assert result.data == payload
    assert result.attempted_at == previous.attempted_at
    assert result.scraped_at == previous.scraped_at
    assert (result.error.code if result.error is not None else None) == previous.error_code
    assert read(context, link_id).attempted_at == previous.attempted_at
    assert context.commits == 0
    assert len(context.sessions) == 1
    context.github.execute.assert_not_awaited()


def test_refresh_failure_retention_then_cache_reuse_then_new_success(context):
    link_id = context.saved.link_ids[0]
    context.payloads["github"] = {"version": 1}
    first = asyncio.run(context.service.scrape_document(context.saved.document_id, [link_id])).results[0]
    context.failures["github"] = TimeoutError("test-secret")

    failed = asyncio.run(context.service.scrape_document(
        context.saved.document_id, [link_id], refresh=True,
    )).results[0]

    assert failed.status == "failed"
    assert failed.data == first.data
    assert failed.scraped_at == first.scraped_at
    assert failed.attempted_at >= first.attempted_at
    assert failed.error.code == "PROVIDER_TIMEOUT"
    assert context.commits == 2
    cached = asyncio.run(context.new_service().scrape_document(context.saved.document_id, [link_id])).results[0]
    assert cached == failed
    assert context.commits == 2
    assert context.github.execute.await_count == 2

    context.failures.clear()
    context.payloads["github"] = {"version": 2}
    final = asyncio.run(context.service.scrape_document(
        context.saved.document_id, [link_id], refresh=True,
    )).results[0]
    assert final.status == "succeeded"
    assert final.data == {"version": 2}
    assert final.error is None
    assert final.scraped_at == final.attempted_at
    assert count_results(context) == 1
    assert context.commits == 3


@pytest.mark.parametrize("status", ["failed", "skipped"])
def test_unsuccessful_attempt_without_successful_data_retries(context, status):
    link_id = context.saved.link_ids[0]
    save(context, link_id, status=status, error_code="PROVIDER_TIMEOUT")

    response = asyncio.run(context.service.scrape_document(context.saved.document_id, [link_id]))

    assert response.results[0].status == "succeeded"
    context.github.execute.assert_awaited_once()
    assert count_results(context) == 1


@pytest.mark.parametrize("data, scraped_at", [({}, None), (None, datetime.now(timezone.utc))])
def test_cache_requires_both_payload_and_successful_timestamp(context, data, scraped_at):
    link_id = context.saved.link_ids[0]
    with Session(context.engine) as session:
        session.add(ScrapeResult(link_id=link_id, status="succeeded", data=data, scraped_at=scraped_at))
        session.commit()

    response = asyncio.run(context.service.scrape_document(context.saved.document_id, [link_id]))

    assert response.results[0].status == "succeeded"
    context.github.execute.assert_awaited_once()


def test_unsupported_post_retains_previous_success_get_does_not_change_state(context):
    link_id = context.saved.link_ids[2]
    save(context, link_id, data={"legacy": "successful payload"})
    old = read(context, link_id)
    before = asyncio.run(context.service.get_document_results(context.saved.document_id))
    assert before.results[2].status == "succeeded"
    assert before.results[2].supported is False
    assert context.commits == 0

    result = asyncio.run(context.service.scrape_document(context.saved.document_id, [link_id])).results[0]

    assert result.status == "skipped"
    assert result.supported is False
    assert result.data == old.data
    assert result.scraped_at == old.scraped_at
    assert result.error.code == "UNSUPPORTED_URL"
    assert read(context, link_id).provider is None
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()


def test_saved_platform_metadata_is_preserved_but_does_not_select_provider(context):
    github_id = context.saved.link_ids[0]
    url = "https://WWW.GitHub.com/Alice/?x=1#top"
    with Session(context.engine) as session:
        link = session.get(PDFLink, github_id)
        assert link is not None
        link.platform = "linkedin"
        link.url = url
        session.commit()

    result = asyncio.run(context.service.scrape_document(context.saved.document_id, [github_id])).results[0]

    assert result.platform == "linkedin"
    assert result.url == url
    assert result.supported is True
    assert read(context, github_id).provider == "github"
    context.github.execute.assert_awaited_once()
    context.linkedin.execute.assert_not_awaited()


@pytest.mark.parametrize("failure_point", ["upsert", "commit_integrity", "commit_unavailable", "commit_unexpected"])
def test_write_failure_rolls_back_all_changes_and_does_not_return_success(context, monkeypatch, failure_point):
    link_id = context.saved.link_ids[0]
    save(context, link_id, data={"before": True})
    previous = read(context, link_id)
    error_type = OperationalError if failure_point == "commit_unavailable" else IntegrityError
    failure = (RuntimeError("test-secret") if failure_point == "commit_unexpected"
               else error_type("private SQL", {}, Exception("test-secret")))
    calls = 0

    def fail_second_insert(conn, cursor, statement, parameters, execution_context, many):
        nonlocal calls
        if statement.startswith("INSERT INTO scrape_results"):
            calls += 1
            if calls == 2:
                raise failure

    if failure_point == "upsert":
        event.listen(context.engine, "before_cursor_execute", fail_second_insert)
    else:
        def fail_commit(session):
            context.commits += 1
            raise failure

        monkeypatch.setattr(context.session_type, "commit", fail_commit)

    try:
        with pytest.raises(
            PDFDatabaseUnavailableError if failure_point == "commit_unavailable" else PDFPersistenceError,
        ):
            asyncio.run(context.service.scrape_document(context.saved.document_id, refresh=True))
    finally:
        if failure_point == "upsert":
            event.remove(context.engine, "before_cursor_execute", fail_second_insert)

    restored = read(context, link_id)
    assert restored.data == previous.data
    assert restored.attempted_at == previous.attempted_at
    assert count_results(context) == 1
    assert context.rollbacks == 1
    assert not context.active


def test_persistence_retains_success_written_by_another_request_during_provider_work(context):
    link_id = context.saved.link_ids[0]
    context.failures["github"] = TimeoutError("test-secret")
    context.on_execute = lambda provider, targets: save(context, link_id, data={"concurrent": True})

    result = asyncio.run(context.service.scrape_document(context.saved.document_id, [link_id])).results[0]

    assert result.status == "failed"
    assert result.data == {"concurrent": True}
    assert result.scraped_at is not None
    assert count_results(context) == 1


def test_document_deleted_during_provider_work_causes_controlled_storage_failure(context):
    def delete_document(provider, targets):
        with Session(context.engine) as session:
            session.execute(sa.delete(PDFDocument).where(PDFDocument.id == context.saved.document_id))
            session.commit()

    context.on_execute = delete_document
    with pytest.raises(PDFPersistenceError):
        asyncio.run(context.service.scrape_document(context.saved.document_id, [context.saved.link_ids[0]]))

    assert count_results(context) == 0
    assert context.rollbacks == 1


def test_read_only_results_survive_new_service_and_preserve_order_without_dml(context):
    github_id, linkedin_id, unsupported_id = context.saved.link_ids
    save(context, github_id, data={"profile": {"user": "alice"}})
    save(context, linkedin_id, status="failed", error_code="MISSING_CREDENTIALS")
    statements = []

    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)

    event.listen(context.engine, "before_cursor_execute", record)
    try:
        response = asyncio.run(context.new_service().get_document_results(context.saved.document_id))
    finally:
        event.remove(context.engine, "before_cursor_execute", record)

    assert [result.link_id for result in response.results] == [github_id, linkedin_id, unsupported_id]
    assert response.results[0].data == {"profile": {"user": "alice"}}
    assert response.results[1].error.code == "MISSING_CREDENTIALS"
    assert response.results[2].status == "not_scraped"
    assert response.results[2].supported is False
    assert response.results[2].attempted_at is response.results[2].scraped_at is None
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert context.commits == 0
    assert count_results(context) == 2
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()


def test_empty_saved_document_returns_empty_results_without_write_session(context):
    with Session(context.engine) as session:
        document = PDFDocument(filename="empty.pdf", identifier="empty.pdf", content="", links=[])
        session.add(document)
        session.flush()
        document_id = document.id
        session.commit()

    assert asyncio.run(context.service.get_document_results(document_id)).results == []
    assert asyncio.run(context.service.scrape_document(document_id)).results == []
    assert context.commits == 0
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()
