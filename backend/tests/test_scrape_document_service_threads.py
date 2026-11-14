import asyncio
from datetime import datetime, timezone
from threading import Barrier, Event, Lock, get_ident
from types import SimpleNamespace
from uuid import UUID, uuid4

import anyio
import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pdf.models import PDFDocument
from pdf.repository import PDFRepository
from scraper.dependencies import get_scrape_document_service
from scraper.models import ScrapeResult
from scraper.provider_registry import ProviderRegistry
from scraper.repository import ScrapeResultRepository
from scraper.router import router
from scraper.scraper import ProviderOutcome
from scraper.service import ScrapeDocumentService


@pytest.fixture
def context():
    state = SimpleNamespace(
        loop_thread=get_ident(), sessions=[], lock=Lock(), links={},
        blocked_phase=None, entered=Event(), release=Event(), closed=Event(),
        barriers={}, fail_commit=False, provider_calls=[],
    )

    class TrackingSession(Session):
        def __init__(self):
            super().__init__()
            self.owner = get_ident()
            self.phase: str | None = None
            self.document_id: UUID | None = None
            self.operations = []
            self.closed = False
            assert self.owner != state.loop_thread
            with state.lock:
                state.sessions.append(self)

        def record(self, operation):
            assert get_ident() == self.owner
            self.operations.append(operation)

        def pause(self):
            if self.phase in state.barriers:
                state.barriers[self.phase].wait(timeout=5)
            if self.phase == state.blocked_phase:
                state.entered.set()
                assert state.release.wait(timeout=5), "Database phase was never released"

        def __enter__(self):
            self.record("enter")
            return super().__enter__()

        def commit(self):
            self.record("commit")
            self.pause()
            if state.fail_commit:
                raise IntegrityError("test commit", {}, Exception("test failure"))
            super().commit()
            self.record("committed")

        def rollback(self):
            self.record("rollback")
            super().rollback()

        def close(self):
            self.record("close")
            super().close()
            self.closed = True
            if self.phase == state.blocked_phase:
                state.closed.set()

    class ThreadCheckedPDFRepository(PDFRepository):
        def __init__(self, session: Session):
            assert isinstance(session, TrackingSession)
            super().__init__(session)
            self.tracker = session

        def get_by_id(self, document_id):
            self.tracker.phase = "read"
            self.tracker.document_id = document_id
            self.tracker.record("document")
            self.tracker.pause()
            return PDFDocument(id=document_id, filename="cv.pdf", identifier="cv.pdf", content="")

        def get_links_by_document_id(self, document_id):
            self.tracker.record("links")
            return [state.links[document_id]]

    class ThreadCheckedResultRepository(ScrapeResultRepository):
        def __init__(self, session: Session):
            assert isinstance(session, TrackingSession)
            super().__init__(session)
            self.tracker = session

        def get_by_link_ids(self, link_ids):
            self.tracker.record("results")
            return []

        def upsert_result(
            self, link_id, *, provider, status, data=None, error_code=None, attempted_at=None,
        ):
            self.tracker.phase = "write"
            self.tracker.document_id = next(
                key for key, link in state.links.items() if link.id == link_id
            )
            self.tracker.record("upsert")
            now = attempted_at if attempted_at is not None else datetime.now(timezone.utc)
            return ScrapeResult(
                link_id=link_id, provider=provider, status=status, data=data,
                error_code=error_code, attempted_at=now, scraped_at=now,
            )

    class Provider:
        async def execute(self, targets):
            assert get_ident() == state.loop_thread
            target_ids = {target.link_id for target in targets}
            with state.lock:
                assert all(
                    session.closed for session in state.sessions
                    if session.document_id is not None
                    and state.links[session.document_id].id in target_ids
                )
            state.provider_calls.append(targets)
            await asyncio.sleep(0)
            return [
                ProviderOutcome(target.link_id, "github", "succeeded", {"url": target.url})
                for target in targets
            ]

    state.document_id = uuid4()
    state.links[state.document_id] = SimpleNamespace(
        id=uuid4(), platform="github", url="https://github.com/alice",
    )
    state.service = ScrapeDocumentService(
        TrackingSession, ProviderRegistry(github=Provider()),
        pdf_repository_factory=ThreadCheckedPDFRepository,
        result_repository_factory=ThreadCheckedResultRepository,
    )
    yield state
    state.release.set()


async def wait_for_event(event):
    async with asyncio.timeout(3):
        while not event.is_set():
            await asyncio.sleep(0.001)


@pytest.mark.parametrize("phase, operation", [
    ("read", "scrape_document"),
    ("write", "scrape_document"),
    ("read", "get_document_results"),
])
def test_database_phases_leave_event_loop_responsive_and_keep_session_on_owner_thread(
    context, phase, operation,
):
    context.blocked_phase = phase

    async def run():
        task = asyncio.create_task(getattr(context.service, operation)(context.document_id))
        try:
            await wait_for_event(context.entered)
            heartbeat = asyncio.Event()
            asyncio.get_running_loop().call_soon(heartbeat.set)
            await asyncio.wait_for(heartbeat.wait(), timeout=1)
            assert not task.done()
            assert not context.closed.is_set()
            context.release.set()
            response = await task
            assert response.document_id == context.document_id
        finally:
            context.release.set()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())

    assert all(session.closed for session in context.sessions)
    if operation == "scrape_document":
        read, write = context.sessions
        assert read is not write
        assert "commit" not in read.operations
        assert write.operations[-3:] == ["commit", "committed", "close"]


def test_concurrent_requests_use_independent_sessions_during_overlapping_database_phases(context):
    other_id = uuid4()
    context.links[other_id] = SimpleNamespace(
        id=uuid4(), platform="github", url="https://github.com/bob",
    )
    context.barriers = {phase: Barrier(2) for phase in ("read", "write")}
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.dependency_overrides[get_scrape_document_service] = lambda: context.service

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            return await asyncio.wait_for(asyncio.gather(*(
                client.post(f"/api/pdf/{document_id}/scrape", json={"link_ids": "all"})
                for document_id in (context.document_id, other_id)
            )), timeout=10)

    responses = asyncio.run(run())

    assert all(response.status_code == 200 for response in responses)
    assert [response.json()["document_id"] for response in responses] == [
        str(context.document_id), str(other_id),
    ]
    for response, document_id in zip(responses, (context.document_id, other_id)):
        result = response.json()["results"][0]
        assert result["link_id"] == str(context.links[document_id].id)
        assert result["data"] == {"url": context.links[document_id].url}
    assert len(context.sessions) == 4
    assert len({id(session) for session in context.sessions}) == 4
    assert all(session.closed for session in context.sessions)
    for document_id in context.links:
        sessions = [session for session in context.sessions if session.document_id == document_id]
        assert {session.phase for session in sessions} == {"read", "write"}
        assert sum("committed" in session.operations for session in sessions) == 1


@pytest.mark.parametrize("phase, fail_commit", [
    ("read", False), ("write", False), ("write", True),
])
def test_asyncio_cancellation_leaves_cleanup_and_transaction_completion_in_worker(
    context, phase, fail_commit,
):
    context.blocked_phase = phase
    context.fail_commit = fail_commit

    async def run():
        task = asyncio.create_task(context.service.scrape_document(context.document_id))
        try:
            await wait_for_event(context.entered)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert not context.closed.is_set()
        finally:
            context.release.set()
            await asyncio.gather(task, return_exceptions=True)
            await wait_for_event(context.closed)

    asyncio.run(run())

    assert all(session.closed for session in context.sessions)
    if phase == "read":
        assert len(context.sessions) == 1
        assert not context.provider_calls
    else:
        write = context.sessions[-1]
        assert ("rollback" in write.operations) is fail_commit
        assert ("committed" in write.operations) is not fail_commit
        assert write.operations[-1] == "close"


@pytest.mark.parametrize("phase, operation", [
    ("read", "get_document_results"), ("write", "scrape_document"),
])
def test_anyio_cancellation_waits_for_active_database_phase_to_close(context, phase, operation):
    context.blocked_phase = phase
    scopes = []

    async def request():
        with anyio.CancelScope() as scope:
            scopes.append(scope)
            await getattr(context.service, operation)(context.document_id)

    async def run():
        task = asyncio.create_task(request())
        try:
            await wait_for_event(context.entered)
            scopes[0].cancel()
            await asyncio.sleep(0)
            assert not task.done()
            assert not context.closed.is_set()
        finally:
            context.release.set()
            await asyncio.gather(task)

    asyncio.run(run())

    assert context.closed.is_set()
    assert all(session.closed for session in context.sessions)
