import asyncio
from copy import deepcopy
from threading import get_ident
from types import SimpleNamespace
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

from fastapi import FastAPI
from openai import AsyncOpenAI
from pydantic import SecretStr
from fastapi.testclient import TestClient
import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ai.dependencies import get_ai_session_factory, get_document_ai_workflow
from ai.models import DocumentAIAnalysis, DocumentEvaluation
from ai.prompts import (
    CANDIDATE_ASSESSMENT_INSTRUCTIONS, CANDIDATE_EVALUATION_PROMPT_VERSION, RUBRIC_GENERATION_INSTRUCTIONS,
)
from ai.repository import hash_source_text
from ai.provider import estimate_request_input_tokens
from ai.router import router
from ai.schemas import CandidateAssessment, CandidateContext, CandidateEvaluation, EvaluationRubric
from ai.workflow import DocumentAIWorkflow
from core.config import Settings, get_settings
from core import lifespan as lifecycle
from core.database import get_db
from core.exception_handlers import register_exception_handlers
from pdf.models import PDFDocument, PDFLink
from scraper.models import ScrapeResult
from scraper.repository import ScrapeResultRepository
from scraper.dependencies import get_scrape_session_factory
from tests.conftest import evaluation_stage_outputs, raw_ai_response


@pytest.fixture
def context(migrated_postgres_engine, monkeypatch):
    from main import app

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    state = SimpleNamespace(
        engine=migrated_postgres_engine, app=app, sessions=[], failure=None, commit_failure=None,
        provider_output=generated(), loop_thread=None,
        during_generation=None, failure_stage=None, stage_overrides={}, stage_delays={},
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
        await asyncio.sleep(state.stage_delays.get(kwargs["text_format"], 0))
        if state.during_generation is not None:
            state.during_generation()
        if state.failure is not None and state.failure_stage in {None, kwargs["text_format"]}:
            raise state.failure
        if kwargs["text_format"] in state.stage_overrides:
            output = state.stage_overrides[kwargs["text_format"]]
        elif state.provider_output is None:
            output = None
        else:
            rubric, assessment = evaluation_stage_outputs(state.provider_output)
            output = rubric if kwargs["text_format"] is EvaluationRubric else assessment
        return raw_ai_response(output)

    state.client = Mock(spec=AsyncOpenAI)
    state.client.close = AsyncMock()
    state.client.responses = SimpleNamespace(parse=AsyncMock(side_effect=parse))
    state.client.responses.with_raw_response = SimpleNamespace(parse=state.client.responses.parse)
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



def seed_document(context, text="  Alice\nPython  "):
    with Session(context.engine) as session:
        document = PDFDocument(filename="cv.pdf", identifier="cv.pdf", content=text)
        session.add(document)
        session.flush()
        identity = document.id
        session.commit()
    return identity



@pytest.fixture(autouse=True)
def no_live_scrapers(monkeypatch):
    guard = Mock(side_effect=AssertionError("Evaluation must not execute scraping providers"))
    monkeypatch.setattr("scraper.adapters.github_scraper.GithubScraper.execute", guard)
    monkeypatch.setattr("scraper.adapters.apify.harvestapi_linkedin_scraper.HarvestApiLinkedInScraper.execute", guard)
    yield
    guard.assert_not_called()


def generated(quote="Python", status="met", link_id=None):
    return CandidateEvaluation.model_validate({
        "criteria": [{
            "criterion_id": quote.lower(), "name": quote, "description": f"Experience using {quote}",
            "weight": 100, "required": True, "status": status,
            "evidence": [] if status == "unknown" else [{
                "source": "pdf" if link_id is None else "scraped_profile", "link_id": link_id, "quote": quote,
            }], "explanation": "Source evidence supports this assessment." if status != "unknown" else "No evidence.",
        }], "summary": "Assessment based on the supplied job and source evidence.",
    })


def count(context):
    with Session(context.engine) as session:
        return session.scalar(sa.select(sa.func.count()).select_from(DocumentEvaluation))


def post(context, identity, job="Python developer", refresh=False):
    return context.http.post(f"/api/pdf/{identity}/evaluations", json={
        "job_description": job, "refresh": refresh,
    })


def seed_sources(context, identity, github_profile_payload, linkedin_payload):
    with Session(context.engine) as session:
        links = [PDFLink(document_id=identity, platform=platform, url=url) for platform, url in [
            ("github", "https://github.com/alice"), ("linkedin", "https://www.linkedin.com/in/alice"),
        ]]
        session.add_all(links)
        session.flush()
        timestamp = datetime(2026, 11, 10, tzinfo=timezone.utc)
        for link, provider, payload in zip(links, ["github", "linkedin_apify"],
                                           [github_profile_payload, linkedin_payload]):
            ScrapeResultRepository(session).upsert_result(
                link.id, provider=provider, status="succeeded", data=payload, attempted_at=timestamp,
            )
        identities = [link.id for link in links]
        session.commit()
    return identities


def test_upload_evaluate_cache_refresh_and_restart_read(
    context, make_pdf, github_profile_payload, linkedin_payload,
):
    uploaded = context.http.post("/api/upload-pdf", files={
        "pdf": ("cv.pdf", make_pdf(texts=("Alice Python",)), "application/pdf"),
    })
    assert uploaded.status_code == 201
    identity = UUID(uploaded.json()["id"])
    source_ids = seed_sources(context, identity, github_profile_payload, linkedin_payload)
    context.provider_output = generated(link_id=source_ids[1])
    before = len(context.sessions)

    response = post(context, identity, job="  Python developer \n")

    assert response.status_code == 200, response.text
    first = response.json()
    assert UUID(first["id"])
    assert first["document_id"] == str(identity)
    assert first["result"]["score"] == first["result"]["assessment_coverage"] == 100
    assert first["result"]["criteria"][0]["evidence"][0]["link_id"] == str(source_ids[1])
    assert first["job_description"] == "Python developer"
    assert first["job_description_hash"] == hash_source_text("Python developer")
    snapshot = CandidateContext.model_validate(first["candidate_context"])
    assert first["context_hash"] == hash_source_text(snapshot.to_json())
    assert snapshot.pdf_text == uploaded.json()["content"].strip()
    assert [profile.data for profile in snapshot.scraped_profiles] == [{"profile": {
        "user": {"username": "alice", "bio": "Developer"},
        "repos": [{"name": "project", "description": "Example", "language": "Python", "topics": ["api"]}],
    }}, {"experience": linkedin_payload["experience"], "skills": linkedin_payload["skills"]}]
    assert first["model_name"] == "test-model"
    assert first["prompt_version"] == CANDIDATE_EVALUATION_PROMPT_VERSION
    assert first["schema_version"] == "1"
    assert first["created_at"].endswith("Z")
    assert context.client.responses.parse.await_count == 2
    rubric_call = context.client.responses.parse.await_args_list[0].kwargs
    assert rubric_call["instructions"] == RUBRIC_GENERATION_INSTRUCTIONS
    assert rubric_call["text_format"] is EvaluationRubric
    assert rubric_call["input"] == "JOB DESCRIPTION:\nPython developer"
    arguments = context.client.responses.parse.await_args.kwargs
    assert arguments["instructions"] == CANDIDATE_ASSESSMENT_INSTRUCTIONS
    assert arguments["text_format"] is CandidateAssessment
    assert json.loads(arguments["input"].split("CANDIDATE INFORMATION:\n", 1)[1]) == first["candidate_context"]
    assert hash_source_text(arguments["input"].split("CANDIDATE INFORMATION:\n", 1)[1]) == first["context_hash"]
    phases = context.sessions[before:]
    assert len(phases) == 3
    assert all("commit" not in session.operations for session in phases[:-1])
    assert phases[-1].operations.count("commit") == 1
    assert all(session.closed and session.owner != context.loop_thread for session in phases)

    assert post(context, identity).json() == first
    assert context.client.responses.parse.await_count == 2
    context.provider_output = generated(status="partial")
    refreshed = post(context, identity, refresh=True)
    assert refreshed.status_code == 200, refreshed.text
    second = refreshed.json()
    assert second["id"] != first["id"]
    assert second["result"]["score"] == 50
    assert count(context) == 2
    assert post(context, identity).json() == second
    assert context.client.responses.parse.await_count == 4

    fresh = FastAPI()
    fresh.state.openai_client = None
    fresh.include_router(router, prefix="/api")
    register_exception_handlers(fresh)
    fresh.dependency_overrides[get_settings] = lambda: context.settings
    fresh.dependency_overrides[get_ai_session_factory] = lambda: context.factory
    with TestClient(fresh) as http:
        assert http.get(f"/api/pdf/{identity}/evaluations").json() == [second, first]
        assert http.get(f"/api/pdf/{identity}/evaluations/{first['id']}").json() == first
        assert http.post(f"/api/pdf/{identity}/evaluations", json={"job_description": "Python developer"}).json() == second
    assert context.client.responses.parse.await_count == 4
    assert context.http.get(f"/api/pdf/{identity}").status_code == 200
    context.app.dependency_overrides[get_scrape_session_factory] = lambda: context.factory
    assert context.http.get(f"/api/pdf/{identity}/scrape").status_code == 200


def test_missing_credentials_only_affect_cache_misses(context):
    identity = seed_document(context)
    context.provider_output = generated()
    first = post(context, identity).json()
    context.app.state.openai_client = None
    context.settings.openai_api_key = None
    assert post(context, identity).json() == first
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [first]
    assert context.http.get(f"/api/pdf/{identity}/evaluations/{first['id']}").json() == first
    for response in [post(context, identity, refresh=True), post(context, identity, job="Different job")]:
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
    assert count(context) == 1
    assert context.client.responses.parse.await_count == 2


@pytest.mark.parametrize("old_prompt_version", ["1", "2"])
def test_historical_full_snapshot_and_evidence_stay_readable_without_reusing_old_cache(
    context, github_profile_payload, linkedin_payload, old_prompt_version,
):
    from ai.context import CandidateContextBuilder
    from ai.repository import DocumentEvaluationRepository
    from ai.scoring import score_evaluation

    identity = seed_document(context)
    ids = seed_sources(context, identity, github_profile_payload, linkedin_payload)
    historical_context = CandidateContextBuilder(context.factory).build(identity)
    if old_prompt_version == "1":
        for profile, payload in zip(historical_context.scraped_profiles, [github_profile_payload, linkedin_payload]):
            profile.data = deepcopy(payload)
    # Old evaluations may cite a field intentionally omitted by the new policy.
    historical_result = score_evaluation(generated("Alice" if old_prompt_version == "1" else "Python", link_id=ids[1]))
    with Session(context.engine) as session:
        saved = DocumentEvaluationRepository(session).create(
            identity, job_description="Python developer", candidate_context=historical_context,
            result=historical_result, model_name="test-model", prompt_version=old_prompt_version, schema_version="1",
        )
        old_id = saved.id
        old_hash = saved.context_hash
        session.commit()

    response = post(context, identity)
    assert response.status_code == 200, response.text
    current = response.json()
    assert current["id"] != str(old_id)
    assert current["prompt_version"] == "3"
    assert "firstName" not in current["candidate_context"]["scraped_profiles"][1]["data"]
    assert context.client.responses.parse.await_count == 2
    assert count(context) == 2

    context.app.state.openai_client = None
    assert post(context, identity).json() == current
    old_response = context.http.get(f"/api/pdf/{identity}/evaluations/{old_id}")
    assert old_response.status_code == 200
    historical = old_response.json()
    assert historical["candidate_context"] == historical_context.model_dump(mode="json")
    assert historical["context_hash"] == old_hash
    assert historical["result"] == historical_result.model_dump(mode="json")
    assert historical["prompt_version"] == old_prompt_version
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [current, historical]
    with Session(context.engine) as session:
        saved = session.get(DocumentEvaluation, old_id)
        assert saved is not None and saved.candidate_context == historical_context.model_dump(mode="json")
    assert context.client.responses.parse.await_count == 2


def test_cache_uses_selected_evidence_and_model_input_matches_stored_snapshot(
    context, github_profile_payload, linkedin_payload,
):
    identity = seed_document(context)
    ids = seed_sources(context, identity, github_profile_payload, linkedin_payload)
    first = post(context, identity).json()
    changed = deepcopy(github_profile_payload)
    changed["profile"]["user"]["followers"] += 100
    changed["profile"]["repos"][0]["stars"] += 100
    # Change only payload metadata, preserving the source timestamps/freshness.
    with Session(context.engine) as session:
        session.execute(sa.update(ScrapeResult).where(ScrapeResult.link_id == ids[0]).values(data=changed))
        session.commit()
    assert post(context, identity).json() == first
    assert context.client.responses.parse.await_count == 2

    changed["profile"]["user"]["bio"] = "Python and PostgreSQL developer"
    with Session(context.engine) as session:
        session.execute(sa.update(ScrapeResult).where(ScrapeResult.link_id == ids[0]).values(data=changed))
        session.commit()
    response = post(context, identity)
    assert response.status_code == 200, response.text
    current = response.json()
    assert current["id"] != first["id"]
    assert current["context_hash"] != first["context_hash"]
    model_json = context.client.responses.parse.await_args.kwargs["input"].split("CANDIDATE INFORMATION:\n", 1)[1]
    assert hash_source_text(model_json) == current["context_hash"]
    assert json.loads(model_json) == current["candidate_context"]
    assert current["candidate_context"]["scraped_profiles"][0]["data"]["profile"]["user"]["bio"] == changed["profile"]["user"]["bio"]
    assert context.client.responses.parse.await_count == 4
    assert count(context) == 2


def test_quote_from_omitted_source_data_cannot_create_a_persisted_evaluation(
    context, github_profile_payload, linkedin_payload,
):
    identity = seed_document(context)
    ids = seed_sources(context, identity, github_profile_payload, {
        **linkedin_payload, "phone": "SYNTHETIC_CONTACT",
    })
    context.provider_output = generated(link_id=ids[1])
    context.provider_output.criteria[0].evidence[0].quote = "SYNTHETIC_CONTACT"
    response = post(context, identity)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "AI_EVALUATION_SEMANTIC_VALIDATION_FAILED"
    assert count(context) == 0
    assert all("commit" not in session.operations for session in context.sessions)
    assert context.client.responses.parse.await_count == 2
    assert "SYNTHETIC_CONTACT" not in context.client.responses.parse.await_args.kwargs["input"]


@pytest.mark.parametrize("change", ["job", "text", "scrape", "source_timestamp", "model", "prompt", "schema"])
def test_cache_invalidates_changed_input_or_version(context, change, github_profile_payload, linkedin_payload):
    identity = seed_document(context)
    source_ids = seed_sources(context, identity, github_profile_payload, linkedin_payload)
    context.provider_output = generated()
    first = post(context, identity).json()
    job = "Python developer"
    if change == "job":
        job = "Python API developer"
    elif change == "text":
        with Session(context.engine) as session:
            session.execute(sa.update(PDFDocument).where(PDFDocument.id == identity).values(content="Alice Python developer"))
            session.commit()
    elif change in {"scrape", "source_timestamp"}:
        payload = {**github_profile_payload, **({"updated": True} if change == "scrape" else {})}
        with Session(context.engine) as session:
            ScrapeResultRepository(session).upsert_result(
                source_ids[0], provider="github", status="succeeded", data=payload,
                attempted_at=datetime(2026, 11, 11, tzinfo=timezone.utc),
            )
            session.commit()
    elif change == "model":
        context.settings.openai_model = "new-model"
    else:
        # Preserve the real generation service, only change workflow version metadata.
        from ai.adapters.openai import OpenAIProvider
        from ai.service import AIService
        context.app.dependency_overrides[get_document_ai_workflow] = lambda: DocumentAIWorkflow(
            context.factory, lambda: AIService(OpenAIProvider(context.client, "test-model", limiter=asyncio.BoundedSemaphore(4))),
            model_name="test-model",
            evaluation_prompt_version="next" if change == "prompt" else CANDIDATE_EVALUATION_PROMPT_VERSION,
            evaluation_schema_version="2" if change == "schema" else "1",
        )
    second = post(context, identity, job=job)
    assert second.status_code == 200, second.text
    assert second.json()["id"] != first["id"]
    assert count(context) == 2
    assert context.client.responses.parse.await_count == 4


def test_unknown_assessment_persists_null_score_and_coverage(context):
    identity = seed_document(context)
    context.provider_output = generated("Rust", status="unknown")
    response = post(context, identity, job="Rust developer")
    assert response.status_code == 200
    saved = response.json()
    assert saved["result"]["score"] is None
    assert saved["result"]["assessment_coverage"] == 0
    assert saved["result"]["criteria"][0]["status"] == "unknown"
    assert context.http.get(f"/api/pdf/{identity}/evaluations/{saved['id']}").json() == saved


@pytest.mark.parametrize("failure", ["exception", "timeout", "malformed", "weights", "evidence"])
def test_failed_regeneration_preserves_history_and_has_no_partial_writes(context, failure, caplog):
    identity = seed_document(context)
    context.provider_output = generated()
    saved = post(context, identity).json()
    if failure in {"exception", "timeout"}:
        context.failure = (TimeoutError if failure == "timeout" else RuntimeError)("secret-candidate-and-token")
    elif failure == "malformed":
        context.provider_output = CandidateEvaluation.model_construct(criteria=[], summary="Invalid")
    elif failure == "weights":
        context.provider_output.criteria[0].weight = 99
    else:
        context.provider_output.criteria[0].evidence[0].quote = "Invented qualification"
    response = post(context, identity, refresh=True)
    assert response.status_code == (504 if failure == "timeout" else 502)
    expected_code = {
        "timeout": "AI_EVALUATION_TIMEOUT", "exception": "AI_EVALUATION_PROVIDER_FAILED",
        "malformed": "AI_EVALUATION_STRUCTURED_OUTPUT_FAILED",
        "weights": "AI_EVALUATION_SEMANTIC_VALIDATION_FAILED",
        "evidence": "AI_EVALUATION_SEMANTIC_VALIDATION_FAILED",
    }[failure]
    assert response.json()["error"]["code"] == expected_code
    assert "secret-candidate-and-token" not in response.text + caplog.text
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [saved]
    assert post(context, identity).json() == saved
    assert count(context) == 1
    assert context.client.responses.parse.await_count == (4 if failure == "evidence" else 3)


@pytest.mark.parametrize("stage", [EvaluationRubric, CandidateAssessment])
def test_generation_deadline_returns_504_without_writing_or_losing_cached_history(context, stage):
    identity = seed_document(context)
    first = post(context, identity).json()
    context.settings.ai_generation_deadline_seconds = 0.03
    context.stage_delays[stage] = 0.2
    before = len(context.sessions)

    response = post(context, identity, refresh=True)

    assert response.status_code == 504
    assert response.json() == {"error": {
        "code": "AI_EVALUATION_TIMEOUT", "message": "The candidate evaluation timed out.", "details": [],
    }}
    expected_calls = 3 if stage is EvaluationRubric else 4
    assert context.client.responses.parse.await_count == expected_calls
    assert all(session.closed and "commit" not in session.operations for session in context.sessions[before:])
    assert context.engine.pool.checkedout() == 0
    assert count(context) == 1

    # Cache/history reads never resolve the now-unavailable provider and do not
    # inherit the tiny generation deadline, even though database reads take time.
    context.app.state.openai_client = None
    context.settings.ai_generation_deadline_seconds = 0.001
    assert post(context, identity).json() == first
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [first]
    assert context.client.responses.parse.await_count == expected_calls


def test_waiting_for_shared_limiter_holds_no_session_and_cache_bypasses_it(context, monkeypatch):
    identity = seed_document(context)
    limiter = context.app.state.ai_generation_limiter
    capacity = context.settings.ai_max_concurrent_requests

    async def hold_permits():
        for _ in range(capacity):
            await limiter.acquire()

    def release_permits():
        for _ in range(capacity):
            limiter.release()

    context.http.portal.call(hold_permits)
    original_acquire = limiter.acquire
    waiting_checks = []

    async def checked_acquire():
        # Check at the actual wait boundary, not only after timeout cleanup.
        assert all(session.closed for session in context.sessions)
        assert context.engine.pool.checkedout() == 0
        waiting_checks.append(True)
        return await original_acquire()

    monkeypatch.setattr(limiter, "acquire", checked_acquire)
    try:
        context.settings.ai_generation_deadline_seconds = 0.03
        response = post(context, identity)
        assert response.status_code == 504
        assert response.json()["error"]["code"] == "AI_EVALUATION_TIMEOUT"
        context.client.responses.parse.assert_not_awaited()
        assert limiter.locked()
        assert all(session.closed and "commit" not in session.operations for session in context.sessions)
        assert context.engine.pool.checkedout() == 0
        assert count(context) == 0
        assert len(waiting_checks) == 1
    finally:
        context.http.portal.call(release_permits)

    context.settings.ai_generation_deadline_seconds = 90
    saved = post(context, identity).json()
    assert UUID(saved["id"])
    assert context.client.responses.parse.await_count == 2
    assert count(context) == 1
    context.http.portal.call(hold_permits)
    try:
        before_cache = len(waiting_checks)
        context.app.state.openai_client = None
        context.settings.ai_generation_deadline_seconds = 0.001
        assert post(context, identity).json() == saved
        assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [saved]
        assert limiter.locked()
        assert context.client.responses.parse.await_count == 2
        assert context.engine.pool.checkedout() == 0
        assert len(waiting_checks) == before_cache
    finally:
        context.http.portal.call(release_permits)


@pytest.mark.parametrize("stage", ["rubric", "assessment"])
def test_input_budget_rejection_preserves_saved_history_and_cache_without_credentials(context, stage):
    identity = seed_document(context)
    saved = post(context, identity).json()
    assert context.client.responses.parse.await_count == 2
    setattr(context.settings, f"ai_{stage}_max_input_tokens", 1)
    before = len(context.sessions)

    response = post(context, identity, refresh=True)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == f"AI_{stage.upper()}_INPUT_TOO_LARGE"
    assert response.json()["error"]["details"] == []
    assert context.client.responses.parse.await_count == 2
    assert count(context) == 1
    assert all(session.closed and "commit" not in session.operations for session in context.sessions[before:])
    assert context.engine.pool.checkedout() == 0
    context.app.state.openai_client = None
    assert post(context, identity).json() == saved
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [saved]
    assert context.client.responses.parse.await_count == 2


def test_complete_assessment_overflow_makes_no_assessment_call_or_partial_write(context):
    identity = seed_document(context)
    saved = post(context, identity).json()
    snapshot = CandidateContext.model_validate(saved["candidate_context"])
    rubric = evaluation_stage_outputs(context.provider_output)[0]
    complete_size = estimate_request_input_tokens(
        instructions=CANDIDATE_ASSESSMENT_INSTRUCTIONS,
        input_text=f"VALIDATED RUBRIC:\n{rubric.model_dump_json()}\n\nCANDIDATE INFORMATION:\n{snapshot.to_json()}",
        output_schema=CandidateAssessment,
    )
    context.settings.ai_assessment_max_input_tokens = complete_size - 1

    response = post(context, identity, refresh=True)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "AI_ASSESSMENT_INPUT_TOO_LARGE"
    assert context.client.responses.parse.await_count == 3
    assert context.client.responses.parse.await_args.kwargs["text_format"] is EvaluationRubric
    assert count(context) == 1
    assert post(context, identity).json() == saved
    assert context.client.responses.parse.await_count == 3


@pytest.mark.parametrize("failure, status", [
    (OperationalError("secret SQL", {}, Exception("secret database")), 503),
    (IntegrityError("secret SQL", {}, Exception("secret constraint")), 500),
])
def test_commit_failure_rolls_back_and_never_returns_success(context, failure, status, caplog):
    identity = seed_document(context)
    context.provider_output = generated()
    saved = post(context, identity).json()
    context.commit_failure = failure
    response = post(context, identity, refresh=True)
    assert response.status_code == status
    assert "secret" not in response.text + caplog.text
    assert "rollback" in context.sessions[-1].operations
    assert count(context) == 1
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [saved]


def test_gets_are_read_only_and_do_not_rebuild_changed_context(context):
    identity = seed_document(context)
    context.provider_output = generated()
    saved = post(context, identity).json()
    with Session(context.engine) as session:
        session.execute(sa.update(PDFDocument).where(PDFDocument.id == identity).values(content="Changed CV"))
        session.commit()
    context.client.responses.parse.side_effect = AssertionError("GET cannot generate")
    statements = []
    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)
    event.listen(context.engine, "before_cursor_execute", record)
    try:
        assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [saved]
        assert context.http.get(f"/api/pdf/{identity}/evaluations/{saved['id']}").json() == saved
    finally:
        event.remove(context.engine, "before_cursor_execute", record)
    assert statements and all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert all("commit" not in session.operations for session in context.sessions[-2:])
    assert context.client.responses.parse.await_count == 2


def test_missing_documents_evaluations_and_cross_document_access(context):
    identity = seed_document(context)
    other = seed_document(context)
    context.provider_output = generated()
    saved = post(context, identity).json()
    assert context.http.get(f"/api/pdf/{other}/evaluations").json() == []
    for url in [f"/api/pdf/{identity}/evaluations/{uuid4()}", f"/api/pdf/{other}/evaluations/{saved['id']}"]:
        response = context.http.get(url)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "AI_EVALUATION_NOT_FOUND"
    missing = uuid4()
    for response in [post(context, missing), context.http.get(f"/api/pdf/{missing}/evaluations"),
                     context.http.get(f"/api/pdf/{missing}/evaluations/{uuid4()}")]:
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "PDF_NOT_FOUND"
    assert context.client.responses.parse.await_count == 2


def test_empty_pdf_rejected_but_cached_profile_only_input_is_valid(context, github_profile_payload, linkedin_payload):
    identity = seed_document(context, text=" \n ")
    response = post(context, identity)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "AI_INVALID_CANDIDATE_CONTEXT"
    context.client.responses.parse.assert_not_awaited()
    source_ids = seed_sources(context, identity, github_profile_payload, linkedin_payload)
    context.provider_output = generated(link_id=source_ids[0])
    response = post(context, identity)
    assert response.status_code == 200, response.text
    assert response.json()["candidate_context"]["pdf_text"] == ""
    assert count(context) == 1


def test_normalized_pdf_and_job_whitespace_reuse_cached_evaluation(context):
    identity = seed_document(context)
    saved = post(context, identity).json()
    with Session(context.engine) as session:
        session.execute(sa.update(PDFDocument).where(PDFDocument.id == identity).values(
            content="\n\tAlice\nPython \n",
        ))
        session.commit()
    assert post(context, identity, job="\n Python developer \t").json() == saved
    assert context.client.responses.parse.await_count == 2
    assert count(context) == 1


@pytest.mark.parametrize("malformed", [False, True])
@pytest.mark.parametrize("stage", [EvaluationRubric, CandidateAssessment])
def test_first_generation_failure_creates_no_evaluation(context, malformed, stage):
    identity = seed_document(context)
    if malformed:
        context.stage_overrides[stage] = None
    else:
        context.failure = RuntimeError("test-secret")
        context.failure_stage = stage
    response = post(context, identity)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == (
        "AI_EVALUATION_STRUCTURED_OUTPUT_FAILED" if malformed else "AI_EVALUATION_PROVIDER_FAILED"
    )
    assert count(context) == 0
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == []
    assert all("commit" not in session.operations for session in context.sessions)
    assert context.client.responses.parse.await_count == (1 if stage is EvaluationRubric else 2)


def test_failure_after_repository_flush_rolls_back_entire_evaluation(context, monkeypatch):
    from ai.repository import DocumentEvaluationRepository

    identity = seed_document(context)
    create = DocumentEvaluationRepository.create

    def fail_after_flush(repository, *args, **kwargs):
        create(repository, *args, **kwargs)
        raise IntegrityError("private-sql", {}, Exception("test-secret"))

    monkeypatch.setattr(DocumentEvaluationRepository, "create", fail_after_flush)
    response = post(context, identity)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PDF_PERSISTENCE_FAILED"
    assert "rollback" in context.sessions[-1].operations
    assert count(context) == 0
    assert context.client.responses.parse.await_count == 2


def test_document_deleted_during_generation_prevents_partial_evaluation(context):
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


@pytest.mark.parametrize("stage", [EvaluationRubric, CandidateAssessment])
def test_cancelled_evaluation_propagates_without_persistence(context, stage):
    from ai.adapters.openai import OpenAIProvider
    from ai.service import AIService

    identity = seed_document(context)
    context.failure = asyncio.CancelledError()
    context.failure_stage = stage
    workflow = DocumentAIWorkflow(
        context.factory, lambda: AIService(OpenAIProvider(context.client, "test-model", limiter=asyncio.BoundedSemaphore(4))),
        model_name="test-model",
    )
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(workflow.evaluate_document(identity, "Python developer"))
    assert all(session.closed and "commit" not in session.operations for session in context.sessions)
    assert count(context) == 0
    assert context.client.responses.parse.await_count == (1 if stage is EvaluationRubric else 2)


def test_evaluation_does_not_read_or_modify_historical_cv_analyses(context):
    identity = seed_document(context)
    historical_result = {"identity": {"name": "Alice"}, "preserve_unknown_legacy_field": [1, 2]}
    with Session(context.engine) as session:
        historical = DocumentAIAnalysis(
            document_id=identity, result=historical_result, source_hash=hash_source_text("Historical text"),
            model_name="historical-model", prompt_version="old-prompt", schema_version="old-schema",
        )
        session.add(historical)
        session.flush()
        historical_id = historical.id
        session.commit()

    statements = []
    def record(conn, cursor, statement, parameters, execution_context, many):
        statements.append(statement)

    event.listen(context.engine, "before_cursor_execute", record)
    try:
        saved = post(context, identity).json()
        assert UUID(saved["id"])
        assert post(context, identity).json() == saved
        assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [saved]
        assert context.http.get(f"/api/pdf/{identity}/evaluations/{saved['id']}").json() == saved
        assert context.http.get(f"/api/pdf/{identity}").status_code == 200
    finally:
        event.remove(context.engine, "before_cursor_execute", record)
    assert statements and all("document_ai_analyses" not in statement.lower() for statement in statements)

    with Session(context.engine) as session:
        historical = session.get(DocumentAIAnalysis, historical_id)
        assert historical is not None
        assert historical.result == historical_result
        assert historical.model_name == "historical-model"
        assert historical.prompt_version == "old-prompt"
        assert historical.schema_version == "old-schema"
    assert context.client.responses.parse.await_count == 2
