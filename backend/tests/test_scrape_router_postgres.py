import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from core.config import Settings
from core.database import get_db
from scraper.dependencies import (
    get_github_scraper, get_linkedin_scraper,
    get_scrape_document_service, get_scrape_session_factory,
)
from scraper.models import ScrapeResult
from scraper.provider_registry import ProviderRegistry
from scraper.repository import ScrapeResultRepository
from scraper.scraper import ProviderOutcome, ScrapeProvider
from scraper.service import ScrapeDocumentService
from scraper.url_classifier import classify_url


@pytest.fixture
def context(migrated_postgres_engine, github_profile_payload, github_repo_payload, linkedin_payload):
    from main import app

    state = SimpleNamespace(
        app=app, engine=migrated_postgres_engine, sessions=[], failed_ids={}, group_errors={},
        headline="Engineer", github_data=github_profile_payload,
    )

    def session_factory():
        session = Session(state.engine, autoflush=False)
        session.commit = Mock(wraps=session.commit)
        session.rollback = Mock(wraps=session.rollback)
        state.sessions.append(session)
        return session

    def get_test_db():
        with session_factory() as session:
            yield session

    def execute(provider):
        async def run(targets):
            assert all(not session.in_transaction() for session in state.sessions)
            assert getattr(state.engine.pool, "checkedout")() == 0
            await asyncio.sleep(0)
            assert getattr(state.engine.pool, "checkedout")() == 0
            if provider in state.group_errors:
                raise state.group_errors[provider]
            outcomes = []
            for target in reversed(targets):
                if target.link_id in state.failed_ids:
                    outcomes.append(ProviderOutcome(
                        target.link_id, provider, "failed", error_code=state.failed_ids[target.link_id],
                    ))
                    continue
                if provider == "github":
                    classification = classify_url(target.url)
                    assert classification is not None
                    payload = (github_repo_payload if classification.kind == "github_repository"
                               else state.github_data)
                else:
                    payload = {**linkedin_payload, "linkedinUrl": target.url, "headline": state.headline}
                outcomes.append(ProviderOutcome(target.link_id, provider, "succeeded", deepcopy(payload)))
            return outcomes
        return run

    state.factory = session_factory
    state.github, state.linkedin = Mock(spec=ScrapeProvider), Mock(spec=ScrapeProvider)
    state.github.execute = AsyncMock(side_effect=execute("github"))
    state.linkedin.execute = AsyncMock(side_effect=execute("linkedin_apify"))
    state.registry = ProviderRegistry(github=state.github, linkedin_apify=state.linkedin)
    original = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_scrape_session_factory] = lambda: session_factory
    app.dependency_overrides[get_github_scraper] = lambda: state.github
    app.dependency_overrides[get_linkedin_scraper] = lambda: state.linkedin

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            state.client = client
            yield state
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original)


def result_count(context):
    with Session(context.engine) as session:
        return session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult))


def test_upload_scrape_saved_get_fresh_service_cache_and_refresh_end_to_end(context, make_pdf, monkeypatch):
    urls = ["https://github.com/alice", "https://github.com/alice/project",
            "https://linkedin.com/in/bob", "https://linkedin.com/in/charlie", "https://example.com/profile"]
    upload = context.client.post(
        "/api/upload-pdf", files={"pdf": ("cv.pdf", make_pdf(urls=urls), "application/pdf")},
    )
    assert upload.status_code == 201
    document = upload.json()
    document_id = document["id"]
    ids = {link["url"]: UUID(link["id"]) for link in document["links"]}
    assert len(ids) == 5
    context.failed_ids[ids[urls[2]]] = "PROVIDER_TIMEOUT"
    monkeypatch.setattr("pdf.service.PDFParser", Mock(side_effect=AssertionError("Unexpected parsing")))
    url = f"/api/pdf/{document_id}/scrape"
    before = len(context.sessions)

    response = context.client.post(url, json={"link_ids": "all"})

    assert response.status_code == 200
    first = response.json()
    by_id = {row["link_id"]: row for row in first["results"]}
    assert by_id[str(ids[urls[0]])]["status"] == "succeeded"
    assert by_id[str(ids[urls[2]])]["error"]["code"] == "PROVIDER_TIMEOUT"
    assert by_id[str(ids[urls[3]])]["data"]["experience"][0]["companyName"] == "Example Ltd"
    assert by_id[str(ids[urls[4]])]["status"] == "skipped"
    assert by_id[str(ids[urls[4]])]["supported"] is False
    context.github.execute.assert_awaited_once()
    context.linkedin.execute.assert_awaited_once()
    assert {target.link_id for target in context.github.execute.await_args.args[0]} == {
        ids[urls[0]], ids[urls[1]],
    }
    assert {target.link_id for target in context.linkedin.execute.await_args.args[0]} == {
        ids[urls[2]], ids[urls[3]],
    }
    assert len(context.sessions) - before == 2
    context.sessions[-2].commit.assert_not_called()
    context.sessions[-1].commit.assert_called_once()
    assert context.sessions[-2] is not context.sessions[-1]

    with Session(context.engine) as session:
        stored = {str(row.link_id): row for row in session.scalars(sa.select(ScrapeResult))}
        assert set(stored) == {str(identity) for identity in ids.values()}
        assert stored[str(ids[urls[0]])].provider == "github"
        assert stored[str(ids[urls[3]])].provider == "linkedin_apify"
        for identity, result in by_id.items():
            assert stored[identity].status == result["status"]
            assert stored[identity].data == result["data"]

    assert context.client.get(url).json() == first
    fresh_service = ScrapeDocumentService(context.factory, context.registry)
    context.app.dependency_overrides[get_scrape_document_service] = lambda: fresh_service
    assert context.client.get(url).json() == first
    del context.app.dependency_overrides[get_scrape_document_service]

    github_id = ids[urls[0]]
    cached = context.client.post(url, json={"link_ids": [str(github_id)]})
    assert cached.status_code == 200
    assert cached.json()["results"] == [by_id[str(github_id)]]
    assert context.github.execute.await_count == 1

    context.failed_ids[github_id] = "PROVIDER_TIMEOUT"
    refresh = context.client.post(url, json={"link_ids": [str(github_id)], "refresh": True})
    assert refresh.status_code == 200
    failed = refresh.json()["results"][0]
    assert failed["status"] == "failed"
    assert failed["data"] == by_id[str(github_id)]["data"]
    assert failed["scraped_at"] == by_id[str(github_id)]["scraped_at"]
    assert failed["attempted_at"] != by_id[str(github_id)]["attempted_at"]
    assert failed["error"]["code"] == "PROVIDER_TIMEOUT"
    assert context.github.execute.await_count == 2
    assert context.client.post(url, json={"link_ids": [str(github_id)]}).json()["results"] == [failed]
    assert context.github.execute.await_count == 2
    assert failed in context.client.get(url).json()["results"]

    del context.failed_ids[github_id]
    context.github_data = {"profile": {"updated": True}}
    success = context.client.post(url, json={"link_ids": [str(github_id)], "refresh": True})
    assert success.status_code == 200
    assert success.json()["results"][0]["error"] is None
    assert success.json()["results"][0]["data"] == context.github_data
    assert result_count(context) == 5
    assert context.linkedin.execute.await_count == 1

    selection = [str(ids[urls[3]]), str(ids[urls[1]]), str(ids[urls[3]])]
    subset = context.client.post(url, json={"link_ids": selection})
    assert subset.status_code == 200
    assert [row["link_id"] for row in subset.json()["results"]] == selection[:2]
    assert context.client.get(f"/api/pdf/{document_id}").json() == document
    listing = context.client.get("/api/pdf")
    assert listing.status_code == 200
    assert listing.json() == [{key: value for key, value in document.items() if key != "content"}]


def test_all_reuses_cached_links_batches_pending_targets_and_refreshes_all(context):
    from datetime import datetime, timezone
    from pdf.models import PDFDocument, PDFLink

    with Session(context.engine) as session:
        links = [PDFLink(platform=platform, url=url) for platform, url in [
            ("github", "https://github.com/alice"),
            ("github", "https://github.com/alice/project"),
            ("linkedin", "https://linkedin.com/in/bob"),
            ("linkedin", "https://linkedin.com/in/charlie"),
        ]]
        document = PDFDocument(filename="cached.pdf", identifier="cached.pdf", content="Python developer", links=links)
        session.add(document)
        session.flush()
        document_id = document.id
        github_cached, github_pending, linkedin_cached, linkedin_pending = [link.id for link in links]
        for link_id, provider in [(github_cached, "github"), (linkedin_cached, "linkedin_apify")]:
            ScrapeResultRepository(session).upsert_result(
                link_id, provider=provider, status="succeeded",
                data={} if provider == "linkedin_apify" else {"previous": str(link_id)},
                attempted_at=datetime(2026, 10, 30, tzinfo=timezone.utc),
            )
        ScrapeResultRepository(session).upsert_result(
            github_cached, provider="github", status="failed", error_code="PROVIDER_TIMEOUT",
            attempted_at=datetime(2026, 10, 31, tzinfo=timezone.utc),
        )
        session.commit()

    url = f"/api/pdf/{document_id}/scrape"
    previous = {row["link_id"]: row for row in context.client.get(url).json()["results"]}
    before = len(context.sessions)
    first = context.client.post(url, json={"link_ids": "all"})

    assert first.status_code == 200
    results = {row["link_id"]: row for row in first.json()["results"]}
    assert len(results) == 4
    for link_id in [github_cached, linkedin_cached]:
        assert results[str(link_id)] == previous[str(link_id)]
    assert results[str(github_cached)]["status"] == "failed"
    assert results[str(github_cached)]["error"]["code"] == "PROVIDER_TIMEOUT"
    assert results[str(linkedin_cached)]["data"] == {}
    context.github.execute.assert_awaited_once()
    context.linkedin.execute.assert_awaited_once()
    assert [target.link_id for target in context.github.execute.await_args.args[0]] == [github_pending]
    assert [target.link_id for target in context.linkedin.execute.await_args.args[0]] == [linkedin_pending]
    assert len(context.sessions) - before == 2
    context.sessions[-2].commit.assert_not_called()
    context.sessions[-1].commit.assert_called_once()

    # Once every supported link is cached, explicit "all" needs only a read phase.
    statements = []
    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)

    before = len(context.sessions)
    event.listen(context.engine, "before_cursor_execute", record)
    try:
        cached = context.client.post(url, json={"link_ids": "all"})
    finally:
        event.remove(context.engine, "before_cursor_execute", record)

    assert cached.status_code == 200 and cached.json() == first.json()
    assert statements and all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert len(context.sessions) - before == 1
    context.sessions[-1].commit.assert_not_called()
    context.github.execute.assert_awaited_once()
    context.linkedin.execute.assert_awaited_once()

    context.headline = "Updated headline"
    context.github_data = {"profile": {"updated": True}}
    before = len(context.sessions)
    refreshed = context.client.post(url, json={"link_ids": "all", "refresh": True})

    assert refreshed.status_code == 200
    updated = {row["link_id"]: row for row in refreshed.json()["results"]}
    assert updated[str(github_cached)]["data"] == context.github_data
    assert updated[str(linkedin_cached)]["data"]["headline"] == context.headline
    for link_id in [github_cached, linkedin_cached]:
        assert updated[str(link_id)]["attempted_at"] != previous[str(link_id)]["attempted_at"]
    assert context.github.execute.await_count == context.linkedin.execute.await_count == 2
    assert {target.link_id for target in context.github.execute.await_args.args[0]} == {
        github_cached, github_pending,
    }
    assert {target.link_id for target in context.linkedin.execute.await_args.args[0]} == {
        linkedin_cached, linkedin_pending,
    }
    assert len(context.sessions) - before == 2
    context.sessions[-2].commit.assert_not_called()
    context.sessions[-1].commit.assert_called_once()
    assert result_count(context) == 4


def test_get_is_strictly_read_only_and_returns_all_never_scraped_links(context, saved_pdf, monkeypatch):
    monkeypatch.setattr("pdf.service.PDFParser", Mock(side_effect=AssertionError("Unexpected parsing")))
    context.github.execute.side_effect = AssertionError("GET must not execute GitHub")
    context.linkedin.execute.side_effect = AssertionError("GET must not execute LinkedIn")
    statements = []

    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)

    event.listen(context.engine, "before_cursor_execute", record)
    try:
        response = context.client.get(f"/api/pdf/{saved_pdf.document_id}/scrape")
    finally:
        event.remove(context.engine, "before_cursor_execute", record)

    assert response.status_code == 200
    results = response.json()["results"]
    assert [row["link_id"] for row in results] == [str(identity) for identity in saved_pdf.link_ids]
    assert [row["supported"] for row in results] == [True, True, False]
    assert all(row["status"] == "not_scraped" for row in results)
    assert all(row["data"] is row["error"] is row["attempted_at"] is row["scraped_at"] is None for row in results)
    assert statements and all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert result_count(context) == 0
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()
    assert len(context.sessions) == 1
    context.sessions[0].commit.assert_not_called()


@pytest.mark.parametrize("selection, code", [
    ("missing", "REQUEST_VALIDATION_FAILED"), ("null", "REQUEST_VALIDATION_FAILED"),
    ("empty", "REQUEST_VALIDATION_FAILED"), ("mixed", "REQUEST_VALIDATION_FAILED"),
    ("extra_field", "REQUEST_VALIDATION_FAILED"),
    ("bad_literal", "REQUEST_VALIDATION_FAILED"),
    ("string_refresh", "REQUEST_VALIDATION_FAILED"),
    ("numeric_refresh", "REQUEST_VALIDATION_FAILED"),
    ("unknown", "INVALID_LINK_SELECTION"), ("foreign", "INVALID_LINK_SELECTION"),
])
@pytest.mark.parametrize("refresh", [False, True])
def test_invalid_selection_leaves_saved_data_unchanged(
    context, saved_pdf, monkeypatch, selection, code, refresh,
):
    with Session(context.engine) as session:
        ScrapeResultRepository(session).upsert_result(
            saved_pdf.link_ids[0], provider="github", status="succeeded", data={"saved": True},
        )
        session.commit()
    identity = uuid4()
    if selection == "foreign":
        from pdf.models import PDFDocument, PDFLink

        with Session(context.engine) as session:
            session.add(PDFDocument(filename="other.pdf", identifier="other.pdf", content="", links=[
                PDFLink(id=identity, platform="github", url="https://github.com/other"),
            ]))
            session.commit()
    body = {"link_ids": [str(saved_pdf.link_ids[0]), str(identity)], "refresh": refresh}
    if selection == "missing":
        body = {"refresh": refresh}
    elif selection == "null":
        body = {"link_ids": None, "refresh": refresh}
    elif selection == "empty":
        body = {"link_ids": [], "refresh": refresh}
    elif selection == "mixed":
        body = {"link_ids": [str(saved_pdf.link_ids[0]), "all"], "refresh": refresh}
    elif selection == "extra_field":
        body = {"link_ids": "all", "refresh": refresh, "extra": True}
    elif selection == "bad_literal":
        body = {"link_ids": "ALL", "refresh": refresh}
    elif selection == "string_refresh":
        body = {"link_ids": "all", "refresh": "true" if refresh else "false"}
    elif selection == "numeric_refresh":
        body = {"link_ids": "all", "refresh": int(refresh)}

    with Session(context.engine) as session:
        previous = session.execute(sa.select(ScrapeResult.__table__)).all()
    upsert = Mock(side_effect=AssertionError("Invalid selection must not reach persistence"))
    monkeypatch.setattr(ScrapeResultRepository, "upsert_result", upsert)
    statements = []
    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)

    event.listen(context.engine, "before_cursor_execute", record)
    try:
        response = context.client.post(f"/api/pdf/{saved_pdf.document_id}/scrape", json=body)
    finally:
        event.remove(context.engine, "before_cursor_execute", record)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert result_count(context) == 1
    with Session(context.engine) as session:
        assert session.execute(sa.select(ScrapeResult.__table__)).all() == previous
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    upsert.assert_not_called()
    for session in context.sessions:
        session.commit.assert_not_called()
        assert not session.in_transaction()
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()


@pytest.mark.parametrize("method", ["post", "get"])
def test_missing_and_empty_documents(context, method):
    from pdf.models import PDFDocument

    missing_url = f"/api/pdf/{uuid4()}/scrape"
    missing = context.client.post(missing_url, json={"link_ids": "all"}) if method == "post" else context.client.get(missing_url)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "PDF_NOT_FOUND"

    with Session(context.engine) as session:
        empty = PDFDocument(filename="empty.pdf", identifier="empty.pdf", content="", links=[])
        session.add(empty)
        session.flush()
        identity = empty.id
        session.commit()
    url = f"/api/pdf/{identity}/scrape"
    response = context.client.post(url, json={"link_ids": "all"}) if method == "post" else context.client.get(url)

    assert response.status_code == 200
    assert response.json() == {"document_id": str(identity), "results": []}
    assert result_count(context) == 0
    context.github.execute.assert_not_awaited()
    context.linkedin.execute.assert_not_awaited()


@pytest.mark.parametrize("point, status, code", [
    ("upsert", 500, "PDF_PERSISTENCE_FAILED"),
    ("commit", 503, "PDF_DATABASE_UNAVAILABLE"),
])
def test_database_failure_returns_controlled_error_and_rolls_back(context, saved_pdf, monkeypatch, caplog, point, status, code):
    calls = 0

    def fail_second_write(conn, cursor, statement, parameters, execution_context, many):
        nonlocal calls
        if statement.startswith("INSERT INTO scrape_results"):
            calls += 1
            if calls == 2:
                raise IntegrityError("private SQL", {}, Exception("private-db-password"))

    if point == "upsert":
        event.listen(context.engine, "before_cursor_execute", fail_second_write)
    else:
        def fail_commit(session):
            raise OperationalError("private SQL", {}, Exception("private-db-password"))

        monkeypatch.setattr(Session, "commit", fail_commit)
    try:
        response = context.client.post(f"/api/pdf/{saved_pdf.document_id}/scrape", json={"link_ids": "all"})
    finally:
        if point == "upsert":
            event.remove(context.engine, "before_cursor_execute", fail_second_write)

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["details"] == []
    assert "private SQL" not in response.text + caplog.text
    assert "private-db-password" not in response.text + caplog.text
    assert result_count(context) == 0
    context.sessions[-1].rollback.assert_called_once()
    context.github.execute.assert_awaited_once()
    context.linkedin.execute.assert_awaited_once()


def test_missing_apify_token_does_not_prevent_github_or_pdf_operations(context, saved_pdf, monkeypatch):
    from scraper.adapters.apify import apify_actor_runner

    del context.app.dependency_overrides[get_linkedin_scraper]
    settings = Settings(database_url="sqlite://", apify_token=None)
    monkeypatch.setattr(apify_actor_runner, "get_settings", Mock(return_value=settings))
    sdk = Mock(side_effect=AssertionError("Missing credentials must not create SDK client"))
    monkeypatch.setattr(apify_actor_runner, "ApifyClientAsync", sdk)

    response = context.client.post(f"/api/pdf/{saved_pdf.document_id}/scrape", json={"link_ids": "all"})

    assert response.status_code == 200
    results = {row["link_id"]: row for row in response.json()["results"]}
    assert results[str(saved_pdf.link_ids[0])]["status"] == "succeeded"
    assert results[str(saved_pdf.link_ids[1])]["error"]["code"] == "MISSING_CREDENTIALS"
    assert context.client.get("/api/health").status_code == 200
    assert context.client.get("/api/pdf").status_code == 200
    assert context.client.get(f"/api/pdf/{saved_pdf.document_id}").status_code == 200
    sdk.assert_not_called()
