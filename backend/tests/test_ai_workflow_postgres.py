import asyncio
from threading import get_ident
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import AsyncOpenAI
from pydantic import SecretStr
import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ai.adapters.openai import OpenAIProvider
from ai.dependencies import get_ai_session_factory, get_document_ai_workflow
from ai.models import DocumentAIAnalysis
from ai.repository import DocumentAIAnalysisRepository, hash_source_text
from ai.router import router
from ai.output_schemas import CandidateIdentity, CVAnalysis
from ai.service import AIService
from ai.workflow import DocumentAIWorkflow
from core import lifespan as lifecycle
from core.config import Settings, get_settings
from core.database import get_db
from core.exception_handlers import register_exception_handlers
from pdf.models import PDFDocument


@pytest.fixture
def context(migrated_postgres_engine, monkeypatch):
    from main import app

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    state = SimpleNamespace(
        engine=migrated_postgres_engine, app=app, sessions=[], failure=None, commit_failure=None,
        analysis=CVAnalysis(identity=CandidateIdentity(name="Alice")), loop_thread=None,
        during_generation=None,
    )
    state.settings = Settings(
        database_url="postgresql+psycopg://test:test@invalid/test",
        openai_api_key=SecretStr("test-only-key"), openai_model="test-model",
    )

    class TrackingSession(Session):
        def __init__(self):
            super().__init__(state.engine, autoflush=False)
            self.owner = get_ident()
            self.closed = False
            self.operations = []
            state.sessions.append(self)

        def record(self, operation):
            assert get_ident() == self.owner
            self.operations.append(operation)

        def add(self, instance, **kwargs):
            self.record("add")
            return super().add(instance, **kwargs)

        def scalars(self, *args, **kwargs):
            self.record("read")
            return super().scalars(*args, **kwargs)

        def flush(self, *args, **kwargs):
            self.record("flush")
            return super().flush(*args, **kwargs)

        def commit(self):
            self.record("commit")
            if state.commit_failure is not None:
                raise state.commit_failure
            return super().commit()

        def rollback(self):
            self.record("rollback")
            return super().rollback()

        def close(self):
            self.record("close")
            super().close()
            self.closed = True

    async def parse(**kwargs):
        state.loop_thread = get_ident()
        assert all(session.closed and session.owner != state.loop_thread for session in state.sessions)
        assert state.engine.pool.checkedout() == 0
        await asyncio.sleep(0)
        if state.during_generation is not None:
            state.during_generation()
        if state.failure is not None:
            raise state.failure
        return SimpleNamespace(output_parsed=state.analysis)

    state.client = Mock(spec=AsyncOpenAI)
    state.client.close = AsyncMock()
    state.client.responses = SimpleNamespace(parse=AsyncMock(side_effect=parse))
    state.factory = TrackingSession
    monkeypatch.setattr(lifecycle, "get_settings", lambda: state.settings)
    monkeypatch.setattr(lifecycle, "get_engine", lambda: state.engine)
    monkeypatch.setattr(lifecycle, "AsyncOpenAI", Mock(return_value=state.client))

    def get_test_db():
        with TrackingSession() as session:
            yield session

    overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_settings] = lambda: state.settings
    app.dependency_overrides[get_ai_session_factory] = lambda: TrackingSession
    app.dependency_overrides[get_db] = get_test_db
    try:
        with TestClient(app, raise_server_exceptions=False) as http:
            state.http = http
            yield state
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(overrides)
    assert all(session.closed for session in state.sessions)


def count(context):
    with Session(context.engine) as session:
        return session.scalar(sa.select(sa.func.count()).select_from(DocumentAIAnalysis))


def seed_document(context, text="  Alice\nPython  "):
    with Session(context.engine) as session:
        document = PDFDocument(filename="cv.pdf", content=text)
        session.add(document)
        session.flush()
        identity = document.id
        session.commit()
    return identity


def post(context, identity, **body):
    return context.http.post(f"/api/pdf/{identity}/analyze", json=body)


def get(context, identity):
    return context.http.get(f"/api/pdf/{identity}/analysis")


def test_upload_analyze_cache_refresh_and_fresh_application_read(context, make_pdf, monkeypatch):
    response = context.http.post(
        "/api/upload-pdf", files={"pdf": ("cv.pdf", make_pdf(texts=("Alice", "Python")), "application/pdf")},
    )
    assert response.status_code == 201
    document = response.json()
    identity = document["id"]
    monkeypatch.setattr("pdf.service.PDFParser", Mock(side_effect=AssertionError("Unexpected reparse")))
    before = len(context.sessions)

    response = post(context, identity)

    assert response.status_code == 200
    first = response.json()
    assert UUID(first["id"])
    assert first["document_id"] == identity
    assert first["result"] == context.analysis.model_dump(mode="json")
    assert first["source_hash"] == hash_source_text(document["content"].strip())
    assert first["model_name"] == "test-model"
    assert first["prompt_version"] == first["schema_version"] == "1"
    assert first["created_at"].endswith("Z")
    context.client.responses.parse.assert_awaited_once()
    assert context.client.responses.parse.await_args.kwargs["input"] == document["content"].strip()
    assert len(context.sessions) - before == 2
    read, write = context.sessions[-2:]
    assert read is not write
    assert "commit" not in read.operations
    assert write.operations.count("commit") == 1
    assert write.operations[-1] == "close"
    assert read.owner != context.loop_thread and write.owner != context.loop_thread

    assert post(context, identity).json() == first
    assert "commit" not in context.sessions[-1].operations
    assert get(context, identity).json() == first
    assert context.client.responses.parse.await_count == 1
    assert count(context) == 1
    with Session(context.engine) as session:
        stored = session.get(DocumentAIAnalysis, UUID(first["id"]))
        assert stored is not None
        assert stored.result == first["result"]

    context.analysis = CVAnalysis(identity=CandidateIdentity(name="Updated Alice"))
    refreshed = post(context, identity, refresh=True)
    assert refreshed.status_code == 200
    second = refreshed.json()
    assert second["id"] != first["id"]
    assert second["result"] == context.analysis.model_dump(mode="json")
    assert count(context) == 2
    assert get(context, identity).json() == second
    assert post(context, identity).json() == second
    assert context.client.responses.parse.await_count == 2

    fresh = FastAPI()
    fresh.state.openai_client = None
    fresh.include_router(router, prefix="/api")
    register_exception_handlers(fresh)
    fresh.dependency_overrides[get_settings] = lambda: context.settings
    fresh.dependency_overrides[get_ai_session_factory] = lambda: context.factory
    with TestClient(fresh) as http:
        assert http.get(f"/api/pdf/{identity}/analysis").json() == second
        assert http.post(f"/api/pdf/{identity}/analyze", json={}).json() == second
    assert context.client.responses.parse.await_count == 2


def test_missing_credentials_only_fail_when_generation_is_needed(context):
    identity = seed_document(context)
    saved = post(context, identity).json()
    context.settings.openai_api_key = None
    context.app.state.openai_client = None

    assert get(context, identity).json() == saved
    assert post(context, identity).json() == saved
    failed = post(context, identity, refresh=True)
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "AI_UNAVAILABLE"
    other = seed_document(context, "Other candidate")
    failed = post(context, other)
    assert failed.status_code == 503
    assert context.client.responses.parse.await_count == 1
    assert count(context) == 1
    assert get(context, identity).json() == saved


def test_get_is_read_only_and_does_not_require_current_generation_model(context):
    identity = seed_document(context)
    saved = post(context, identity).json()
    context.settings.openai_model = "different-model"
    context.app.state.openai_client = None
    context.client.responses.parse.side_effect = AssertionError("GET cannot generate")
    statements = []

    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)

    event.listen(context.engine, "before_cursor_execute", record)
    try:
        response = get(context, identity)
    finally:
        event.remove(context.engine, "before_cursor_execute", record)

    assert response.status_code == 200 and response.json() == saved
    assert statements and all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert "commit" not in context.sessions[-1].operations
    assert count(context) == 1
    assert context.client.responses.parse.await_count == 1


@pytest.mark.parametrize("change", ["text", "model", "prompt", "schema"])
def test_cache_invalidation_uses_all_generation_metadata(context, change):
    identity = seed_document(context)
    first = post(context, identity).json()
    if change == "text":
        with Session(context.engine) as session:
            session.execute(sa.update(PDFDocument).where(PDFDocument.id == identity).values(content="Different text"))
            session.commit()
    elif change == "model":
        context.settings.openai_model = "other-model"
    else:
        workflow = DocumentAIWorkflow(
            context.factory,
            lambda: AIService(OpenAIProvider(context.client, "test-model")),
            model_name="test-model",
            prompt_version="2" if change == "prompt" else "1",
            schema_version="2" if change == "schema" else "1",
        )
        context.app.dependency_overrides[get_document_ai_workflow] = lambda: workflow
    second = post(context, identity)

    assert second.status_code == 200
    assert second.json()["id"] != first["id"]
    assert context.client.responses.parse.await_count == 2
    assert count(context) == 2
    field = {"text": "source_hash", "model": "model_name", "prompt": "prompt_version", "schema": "schema_version"}[change]
    assert second.json()[field] != first[field]


def test_surrounding_whitespace_changes_reuse_the_same_input_hash(context):
    identity = seed_document(context)
    first = post(context, identity).json()
    with Session(context.engine) as session:
        session.execute(sa.update(PDFDocument).where(PDFDocument.id == identity).values(content="\n\tAlice\nPython \n"))
        session.commit()
    assert post(context, identity).json() == first
    assert context.client.responses.parse.await_count == 1


def test_missing_documents_missing_analysis_and_empty_text(context):
    for response in (post(context, uuid4()), get(context, uuid4())):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "PDF_NOT_FOUND"
    identity = seed_document(context)
    missing = get(context, identity)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "AI_ANALYSIS_NOT_FOUND"
    empty = post(context, seed_document(context, "\n\t  "))
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "AI_EMPTY_TEXT"
    context.client.responses.parse.assert_not_awaited()
    assert count(context) == 0


@pytest.mark.parametrize("failure", [RuntimeError("test-secret"), TimeoutError("test-secret")])
def test_provider_failure_keeps_previous_analysis_and_creates_no_partial_row(context, failure, caplog):
    identity = seed_document(context)
    first = post(context, identity).json()
    context.failure = failure

    response = post(context, identity, refresh=True)

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "AI_GENERATION_FAILED"
    assert "test-secret" not in response.text + caplog.text
    assert count(context) == 1
    assert get(context, identity).json() == first
    assert "commit" not in context.sessions[-2].operations


@pytest.mark.parametrize("malformed", [False, True])
def test_first_generation_failure_leaves_no_analysis(context, malformed):
    identity = seed_document(context)
    if malformed:
        context.analysis = None
    else:
        context.failure = RuntimeError("test-secret")

    response = post(context, identity)

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "AI_GENERATION_FAILED"
    assert count(context) == 0
    assert len(context.sessions) == 1
    assert get(context, identity).status_code == 404


@pytest.mark.parametrize("failure", ["insert", "commit", "unavailable"])
def test_storage_failure_rolls_back_and_never_returns_unsaved_results(context, failure, monkeypatch, caplog):
    identity = seed_document(context)
    error = (OperationalError if failure == "unavailable" else IntegrityError)(
        "INSERT private-sql", {}, Exception("test-secret"),
    )
    if failure != "insert":
        context.commit_failure = error
    else:
        create = DocumentAIAnalysisRepository.create

        def fail_after_flush(repository, *args, **kwargs):
            create(repository, *args, **kwargs)
            raise error

        monkeypatch.setattr(DocumentAIAnalysisRepository, "create", fail_after_flush)

    response = post(context, identity)

    assert response.status_code == (503 if failure == "unavailable" else 500)
    assert response.json()["error"]["code"] == (
        "PDF_DATABASE_UNAVAILABLE" if failure == "unavailable" else "PDF_PERSISTENCE_FAILED"
    )
    assert "rollback" in context.sessions[-1].operations
    assert count(context) == 0
    assert context.client.responses.parse.await_count == 1
    assert "test-secret" not in response.text + caplog.text
    assert "private-sql" not in response.text + caplog.text


def test_document_deleted_during_generation_causes_controlled_write_failure(context):
    identity = seed_document(context)

    def delete():
        with Session(context.engine) as session:
            session.execute(sa.delete(PDFDocument).where(PDFDocument.id == identity))
            session.commit()

    context.during_generation = delete
    response = post(context, identity)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PDF_PERSISTENCE_FAILED"
    assert count(context) == 0
    assert "rollback" in context.sessions[-1].operations


def test_generation_cancellation_propagates_without_persistence(context):
    identity = seed_document(context)
    context.failure = asyncio.CancelledError()
    workflow = DocumentAIWorkflow(
        context.factory, lambda: AIService(OpenAIProvider(context.client, "test-model")),
        model_name="test-model",
    )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(workflow.analyze_document(identity))

    assert len(context.sessions) == 1
    assert context.sessions[0].closed
    assert count(context) == 0
