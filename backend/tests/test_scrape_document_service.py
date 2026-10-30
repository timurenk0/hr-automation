import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from pdf.exceptions import PDFNotFoundError
from pdf.models import PDFLink
from pdf.repository import PDFRepository
from scraper.error_mapping import stored_error_body
from scraper.exceptions import ApifyConfigurationError, InvalidLinkSelectionError
from scraper.models import ScrapeResult
from scraper.provider_errors import ProviderErrorCode
from scraper.provider_registry import ProviderRegistry
from scraper.repository import ScrapeResultRepository
from scraper.scraper import ProviderOutcome, ScrapeProvider
from scraper.service import ScrapeDocumentService


@pytest.fixture
def context():
    document_id = uuid4()
    links = [PDFLink(id=UUID(int=number), document_id=document_id, platform=platform, url=url)
             for number, platform, url in [
                 (1, "old-platform", "https://github.com/alice"),
                 (2, "github", "https://github.com/alice/project"),
                 (3, "linkedin", "https://linkedin.com/in/bob"),
                 (4, "github", "https://example.com/profile"),
                 (5, "linkedin", "https://linkedin.com/in/charlie"),
             ]]
    state = SimpleNamespace(
        document_id=document_id, links=links, sessions=[], active=set(), rows={},
    )

    def session_factory():
        session = MagicMock(spec=Session)

        def enter():
            state.active.add(id(session))
            return session

        def exit_session(*args):
            state.active.remove(id(session))

        session.__enter__.side_effect = enter
        session.__exit__.side_effect = exit_session
        state.sessions.append(session)
        return session

    pdfs = Mock(spec=PDFRepository)
    pdfs.get_by_id.return_value = SimpleNamespace(id=document_id)
    pdfs.get_links_by_document_id.return_value = links
    results = Mock(spec=ScrapeResultRepository)
    results.get_by_link_ids.side_effect = lambda ids: [state.rows[key] for key in ids if key in state.rows]

    def save(link_id, *, provider, status, data=None, error_code=None):
        assert len(state.active) == 1
        old = state.rows.get(link_id)
        now = datetime.now(timezone.utc)
        row = ScrapeResult(
            link_id=link_id, provider=provider, status=status,
            data=data if status == "succeeded" else old.data if old is not None else None,
            error_code=error_code, attempted_at=now,
            scraped_at=now if status == "succeeded" else old.scraped_at if old is not None else None,
        )
        state.rows[link_id] = row
        return row

    results.upsert_result.side_effect = save
    github, linkedin = Mock(spec=ScrapeProvider), Mock(spec=ScrapeProvider)

    def execute(provider):
        async def run(targets):
            assert not state.active
            return [ProviderOutcome(target.link_id, provider, "succeeded", {"url": target.url})
                    for target in reversed(targets)]
        return run

    github.execute = AsyncMock(side_effect=execute("github"))
    linkedin.execute = AsyncMock(side_effect=execute("linkedin_apify"))
    registry = ProviderRegistry(github=github, linkedin_apify=linkedin)
    state.service = ScrapeDocumentService(
        session_factory, registry,
        pdf_repository_factory=Mock(return_value=pdfs),
        result_repository_factory=Mock(return_value=results),
    )
    state.pdfs, state.results = pdfs, results
    state.github, state.linkedin, state.registry = github, linkedin, registry

    return state


def test_missing_document_is_controlled_and_does_not_execute(context):
    context.pdfs.get_by_id.return_value = None

    with pytest.raises(PDFNotFoundError):
        asyncio.run(context.service.scrape_document(context.document_id))

    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()
    context.results.upsert_result.assert_not_called()
    assert not context.active


@pytest.mark.parametrize("selection", [[], [UUID(int=999)], [UUID(int=1), UUID(int=999)]])
def test_entire_invalid_selection_is_rejected_before_provider_or_write(context, selection):
    with pytest.raises(InvalidLinkSelectionError) as caught:
        asyncio.run(context.service.scrape_document(context.document_id, selection))

    assert caught.value.status_code == 422
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()
    context.results.get_by_link_ids.assert_not_called()
    context.results.upsert_result.assert_not_called()
    assert len(context.sessions) == 1
    assert not context.active


@pytest.mark.parametrize("arguments", [{}, {"link_ids": None}])
def test_all_links_group_by_validated_url_and_keep_repository_order(context, arguments):
    response = asyncio.run(context.service.scrape_document(context.document_id, **arguments))

    assert [result.link_id for result in response.results] == [link.id for link in context.links]
    assert response.results[0].platform == "old-platform"
    assert [target.link_id for target in context.github.execute.await_args.args[0]] == [UUID(int=1), UUID(int=2)]
    assert [target.link_id for target in context.linkedin.execute.await_args.args[0]] == [UUID(int=3), UUID(int=5)]
    context.github.execute.assert_awaited_once()
    context.linkedin.execute.assert_awaited_once()
    assert response.results[3].status == "skipped"
    assert response.results[3].supported is False
    assert response.results[3].error.code == "UNSUPPORTED_URL"
    assert len(context.sessions) == 2
    assert context.sessions[0] is not context.sessions[1]
    context.sessions[0].commit.assert_not_called()
    context.sessions[1].commit.assert_called_once()
    assert not context.active


def test_explicit_selection_deduplicates_in_request_order(context):
    selection = [UUID(int=2), UUID(int=1), UUID(int=2)]
    response = asyncio.run(context.service.scrape_document(context.document_id, selection))

    assert [result.link_id for result in response.results] == selection[:2]
    assert [result.data["url"] for result in response.results] == [context.links[1].url, context.links[0].url]
    assert {call.args[0] for call in context.results.upsert_result.call_args_list} == set(selection)
    context.linkedin.execute.assert_not_awaited()


def test_empty_document_is_read_only_for_both_operations(context):
    context.pdfs.get_links_by_document_id.return_value = []

    assert asyncio.run(context.service.scrape_document(context.document_id)).results == []
    assert asyncio.run(context.service.get_document_results(context.document_id)).results == []
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()
    context.results.upsert_result.assert_not_called()
    assert len(context.sessions) == 2
    assert all(session.commit.call_count == 0 for session in context.sessions)


@pytest.mark.parametrize("provider", ["github", "linkedin_apify"])
@pytest.mark.parametrize("failure, code", [
    (TimeoutError("test-secret"), "PROVIDER_TIMEOUT"),
    (ApifyConfigurationError(), "MISSING_CREDENTIALS"),
    (RuntimeError("test-secret"), "PROVIDER_UNAVAILABLE"),
])
def test_provider_group_failure_does_not_destroy_other_group(context, provider, failure, code, caplog):
    adapter = context.github if provider == "github" else context.linkedin
    adapter.execute.side_effect = failure

    response = asyncio.run(context.service.scrape_document(context.document_id))

    for result in response.results:
        expected = "github" if result.link_id in {UUID(int=1), UUID(int=2)} else "linkedin_apify"
        if result.link_id == UUID(int=4):
            assert result.status == "skipped"
        elif expected == provider:
            assert result.status == "failed"
            assert result.error.code == code
        else:
            assert result.status == "succeeded"
    assert "test-secret" not in response.model_dump_json()
    assert "test-secret" not in caplog.text


def outcome(link_id, **overrides):
    values: dict[str, Any] = {"link_id": link_id, "provider": "github", "status": "succeeded", "data": {}}
    values.update(overrides)

    return ProviderOutcome(**values)


@pytest.mark.parametrize("overrides", [
    {"provider": "linkedin_apify"}, {"status": "unknown"}, {"data": None},
    {"data": ["wrong"]}, {"data": {"x": object()}}, {"data": {"x": float("nan")}},
    {"error_code": "PROVIDER_TIMEOUT"},
    {"status": "failed", "data": None, "error_code": "test-secret"},
    {"status": "failed", "data": None, "error_code": None},
    {"status": "failed", "data": {"error": "test-secret"}, "error_code": "PROVIDER_TIMEOUT"},
])
def test_malformed_identified_outcome_fails_only_affected_target(context, overrides):
    context.github.execute.side_effect = None
    context.github.execute.return_value = [outcome(UUID(int=1), **overrides), outcome(UUID(int=2))]

    response = asyncio.run(context.service.scrape_document(context.document_id, [UUID(int=1), UUID(int=2)]))

    assert response.results[0].error.code == "INVALID_PROVIDER_RESPONSE"
    assert response.results[0].data is None
    assert response.results[1].status == "succeeded"
    assert response.results[1].data == {}
    assert "test-secret" not in response.model_dump_json()


@pytest.mark.parametrize("records, code", [
    ([], "MISSING_PROVIDER_RESULT"), (None, "INVALID_PROVIDER_RESPONSE"),
    ({"items": []}, "INVALID_PROVIDER_RESPONSE"), ([{}], "INVALID_PROVIDER_RESPONSE"),
    ([outcome(UUID(int=999))], "MISSING_PROVIDER_RESULT"),
])
def test_missing_or_unidentified_outcomes_never_use_position(context, records, code):
    context.github.execute.side_effect = None
    context.github.execute.return_value = records

    response = asyncio.run(context.service.scrape_document(context.document_id, [UUID(int=1)]))

    assert response.results[0].link_id == UUID(int=1)
    assert response.results[0].error.code == code
    assert context.results.upsert_result.call_args.args == (UUID(int=1),)


def test_duplicate_outcomes_are_ambiguous_and_extra_links_are_ignored(context):
    context.github.execute.side_effect = None
    context.github.execute.return_value = [
        outcome(UUID(int=2)), outcome(UUID(int=1), data={"version": 1}),
        outcome(UUID(int=999), data={"extra": True}), outcome(UUID(int=1), data={"version": 2}),
    ]

    response = asyncio.run(context.service.scrape_document(context.document_id, [UUID(int=1), UUID(int=2)]))

    assert response.results[0].error.code == "AMBIGUOUS_PROVIDER_RESULT"
    assert response.results[1].status == "succeeded"
    assert set(context.rows) == {UUID(int=1), UUID(int=2)}


def test_excessively_nested_payload_does_not_abort_unrelated_success(context):
    nested = {}
    for _ in range(1100):
        nested = {"nested": nested}
    context.github.execute.side_effect = None
    context.github.execute.return_value = [
        outcome(UUID(int=1), data=nested), outcome(UUID(int=2)),
    ]

    response = asyncio.run(context.service.scrape_document(
        context.document_id, [UUID(int=1), UUID(int=2)],
    ))

    assert response.results[0].error.code == "INVALID_PROVIDER_RESPONSE"
    assert response.results[1].status == "succeeded"


def test_read_only_retrieval_uses_existing_state_and_safe_error_mapping(context):
    now = datetime.now(timezone.utc)
    context.rows[UUID(int=1)] = ScrapeResult(
        link_id=UUID(int=1), provider="github", status="failed", data={"cached": True},
        error_code="PROVIDER_TIMEOUT", attempted_at=now, scraped_at=now,
    )
    context.rows[UUID(int=4)] = ScrapeResult(
        link_id=UUID(int=4), provider="github", status="failed", data=None,
        error_code="test-secret-token", attempted_at=now, scraped_at=None,
    )

    response = asyncio.run(context.service.get_document_results(context.document_id))

    assert response.results[0].status == "failed"
    assert response.results[0].data == {"cached": True}
    assert response.results[0].error.model_dump() == {
        "code": "PROVIDER_TIMEOUT", "message": "The scraping provider timed out.", "details": [],
    }
    assert response.results[1].status == "not_scraped"
    assert response.results[3].supported is False
    assert response.results[3].status == "failed"
    assert "test-secret-token" not in response.model_dump_json()
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()
    context.results.upsert_result.assert_not_called()
    assert len(context.sessions) == 1
    context.sessions[0].commit.assert_not_called()


@pytest.mark.parametrize("code", list(ProviderErrorCode) + ["TIMEOUT", "RATE_LIMITED"])
def test_known_stored_codes_reuse_existing_error_body(code):
    error = stored_error_body(code)

    assert error is not None
    assert error.code == code
    assert error.message
    assert error.details == []


def test_cancellation_propagates_without_writes(context):
    context.github.execute.side_effect = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(context.service.scrape_document(context.document_id))

    assert len(context.sessions) == 1
    assert not context.active
    context.results.upsert_result.assert_not_called()
