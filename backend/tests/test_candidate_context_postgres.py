import asyncio
from datetime import datetime, timedelta, timezone
from threading import get_ident
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.orm import Session

from ai.context import CandidateContextBuilder
from pdf.exceptions import PDFNotFoundError
from pdf.models import PDFDocument, PDFLink
from scraper.models import ScrapeResult
from scraper.repository import ScrapeResultRepository


@pytest.fixture
def context(migrated_postgres_engine, saved_pdf, monkeypatch):
    from ai.service import AIService
    from scraper.adapters.github_scraper import GithubScraper
    from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper

    state = SimpleNamespace(engine=migrated_postgres_engine, saved=saved_pdf, sessions=[])
    guards = [AsyncMock(side_effect=AssertionError("Context must not execute providers")) for _ in range(3)]
    monkeypatch.setattr(AIService, "evaluate_candidate", guards[0])
    monkeypatch.setattr(GithubScraper, "execute", guards[1])
    monkeypatch.setattr(HarvestApiLinkedInScraper, "execute", guards[2])
    registry = Mock(side_effect=AssertionError("No provider registry should be constructed"))
    monkeypatch.setattr("scraper.provider_registry.ProviderRegistry", registry)

    class ReadSession(Session):
        def __init__(self):
            super().__init__(state.engine, autoflush=False)
            self.owner = get_ident()
            self.closed = False
            state.sessions.append(self)

        def scalars(self, *args, **kwargs):
            assert get_ident() == self.owner
            return super().scalars(*args, **kwargs)

        def close(self):
            assert get_ident() == self.owner
            super().close()
            self.closed = True

        def commit(self):
            raise AssertionError("Context must not commit")

        def flush(self, *args, **kwargs):
            raise AssertionError("Context must not flush writes")

    state.builder = CandidateContextBuilder(ReadSession)
    yield state
    assert all(session.closed for session in state.sessions)
    for guard in guards:
        guard.assert_not_awaited()
    registry.assert_not_called()


def test_context_combines_real_cached_results_with_provenance_and_no_writes(
    context, github_profile_payload, github_repo_payload, linkedin_payload,
):
    first = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)
    latest = first + timedelta(days=1)
    repo_id = uuid4()
    with Session(context.engine) as session:
        session.add(PDFLink(
            id=repo_id, document_id=context.saved.document_id,
            platform="github", url="https://github.com/alice/project",
        ))
        other = PDFDocument(filename="other.pdf", identifier="other.pdf", content="Other person", links=[
            PDFLink(platform="github", url="https://github.com/alice"),
        ])
        session.add(other)
        session.flush()
        results = ScrapeResultRepository(session)
        for identity, provider, payload in (
            (context.saved.link_ids[0], "github", github_profile_payload),
            (repo_id, "github", github_repo_payload),
            (context.saved.link_ids[1], "linkedin_apify", linkedin_payload),
            (other.links[0].id, "github", {"other_document": True}),
        ):
            results.upsert_result(identity, provider=provider, status="succeeded", data=payload, attempted_at=first)
        results.upsert_result(
            context.saved.link_ids[0], provider="github", status="failed",
            error_code="PROVIDER_TIMEOUT", attempted_at=latest,
        )
        results.upsert_result(
            context.saved.link_ids[1], provider=None, status="skipped",
            error_code="UNSUPPORTED_URL", attempted_at=latest,
        )
        session.commit()
    statements = []

    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)

    event.listen(context.engine, "before_cursor_execute", record)
    loop_thread = get_ident()
    try:
        result = asyncio.run(context.builder.build_async(context.saved.document_id))
    finally:
        event.remove(context.engine, "before_cursor_execute", record)

    assert result.pdf_text == "Saved text"
    assert len(result.scraped_profiles) == 3
    by_id = {profile.link_id: profile for profile in result.scraped_profiles}
    github = by_id[context.saved.link_ids[0]]
    linkedin = by_id[context.saved.link_ids[1]]
    assert github.data == {"profile": {
        "user": {"username": "alice", "bio": "Developer"},
        "repos": [{"name": "project", "description": "Example", "language": "Python", "topics": ["api"]}],
    }}
    assert github.provider == "github"
    assert github.url == "https://github.com/alice"
    assert github.scraped_at == first
    assert github.freshness.attempted_at == latest
    assert github.freshness.latest_attempt_status == "failed"
    assert github.freshness.uses_retained_success is True
    assert linkedin.data == {"experience": linkedin_payload["experience"], "skills": linkedin_payload["skills"]}
    assert linkedin.provider is None
    assert linkedin.url == "https://www.linkedin.com/in/alice"
    assert linkedin.scraped_at == first
    assert linkedin.freshness.latest_attempt_status == "skipped"
    assert by_id[repo_id].data == github_repo_payload
    assert by_id[repo_id].freshness.uses_retained_success is False
    assert len(statements) == 3
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert context.sessions[0].owner != loop_thread
    assert context.sessions[0].closed
    assert context.engine.pool.checkedout() == 0
    serialized = result.to_json()

    assert context.builder.build(context.saved.document_id).to_json() == serialized
    with Session(context.engine) as session:
        assert session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult)) == 4
        saved_github = session.get(ScrapeResult, github.link_id)
        saved_linkedin = session.get(ScrapeResult, linkedin.link_id)
        assert saved_github is not None and saved_github.data == github_profile_payload
        assert saved_linkedin is not None and saved_linkedin.data == linkedin_payload
    assert context.sessions[0] is not context.sessions[1]


def test_missing_and_failed_first_attempts_leave_pdf_only_context(context):
    with Session(context.engine) as session:
        ScrapeResultRepository(session).upsert_result(
            context.saved.link_ids[0], provider="github", status="failed", error_code="RESOURCE_NOT_FOUND",
            data={"never_successful": True},
        )
        session.commit()

    result = context.builder.build(context.saved.document_id)

    assert result.document_id == context.saved.document_id
    assert result.pdf_text == "Saved text"
    assert result.scraped_profiles == []
    with Session(context.engine) as session:
        assert session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult)) == 1


def test_successful_empty_payload_is_retained_and_text_is_only_stripped(context):
    with Session(context.engine) as session:
        session.execute(sa.update(PDFDocument).where(PDFDocument.id == context.saved.document_id).values(
            content="  Alice  Müller\n\nPython\t ",
        ))
        ScrapeResultRepository(session).upsert_result(
            context.saved.link_ids[0], provider="github", status="succeeded", data={},
        )
        session.commit()

    result = context.builder.build(context.saved.document_id)

    assert result.pdf_text == "Alice  Müller\n\nPython"
    assert result.scraped_profiles[0].data == {}


def test_latest_successful_payload_replaces_older_success_and_survives_failed_refresh(context):
    stamp = datetime(2026, 10, 30, tzinfo=timezone.utc)
    with Session(context.engine) as session:
        repository = ScrapeResultRepository(session)
        for number in (1, 2):
            repository.upsert_result(
                context.saved.link_ids[0], provider="github", status="succeeded",
                data={"profile": {"bio": f"Developer revision {number}"}}, attempted_at=stamp + timedelta(hours=number),
            )
        repository.upsert_result(
            context.saved.link_ids[0], provider="github", status="failed", error_code="PROVIDER_TIMEOUT",
            attempted_at=stamp + timedelta(hours=3),
        )
        session.commit()

    profile = context.builder.build(context.saved.document_id).scraped_profiles[0]

    assert profile.data == {"profile": {"bio": "Developer revision 2"}}
    assert profile.scraped_at == stamp + timedelta(hours=2)
    assert profile.freshness.attempted_at == stamp + timedelta(hours=3)


def test_missing_document_and_blank_document_without_profiles(context):
    with pytest.raises(PDFNotFoundError):
        context.builder.build(uuid4())
    with Session(context.engine) as session:
        document = PDFDocument(filename="empty.pdf", identifier="empty.pdf", content=" \n\t ")
        session.add(document)
        session.flush()
        identity = document.id
        session.commit()

    result = context.builder.build(identity)

    assert result.pdf_text == ""
    assert result.scraped_profiles == []
