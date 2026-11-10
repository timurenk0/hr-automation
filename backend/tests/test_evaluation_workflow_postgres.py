import json
from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ai.dependencies import get_ai_session_factory, get_document_ai_workflow
from ai.models import DocumentEvaluation
from ai.prompts import CANDIDATE_EVALUATION_INSTRUCTIONS
from ai.repository import hash_source_text
from ai.router import router
from ai.schemas import CandidateContext, CandidateEvaluation
from ai.workflow import DocumentAIWorkflow
from core.config import get_settings
from core.exception_handlers import register_exception_handlers
from pdf.models import PDFDocument, PDFLink
from scraper.repository import ScrapeResultRepository
from scraper.dependencies import get_scrape_session_factory
from tests.test_ai_workflow_postgres import context, seed_document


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
    context.analysis = generated(link_id=source_ids[1])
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
    assert [profile.data for profile in snapshot.scraped_profiles] == [github_profile_payload, linkedin_payload]
    assert first["model_name"] == "test-model"
    assert first["prompt_version"] == first["schema_version"] == "1"
    assert first["created_at"].endswith("Z")
    context.client.responses.parse.assert_awaited_once()
    arguments = context.client.responses.parse.await_args.kwargs
    assert arguments["instructions"] == CANDIDATE_EVALUATION_INSTRUCTIONS
    assert arguments["text_format"] is CandidateEvaluation
    assert json.loads(arguments["input"].split("CANDIDATE INFORMATION:\n", 1)[1]) == first["candidate_context"]
    phases = context.sessions[before:]
    assert len(phases) == 3
    assert all("commit" not in session.operations for session in phases[:-1])
    assert phases[-1].operations.count("commit") == 1
    assert all(session.closed and session.owner != context.loop_thread for session in phases)

    assert post(context, identity).json() == first
    assert context.client.responses.parse.await_count == 1
    context.analysis = generated(status="partial")
    refreshed = post(context, identity, refresh=True)
    assert refreshed.status_code == 200, refreshed.text
    second = refreshed.json()
    assert second["id"] != first["id"]
    assert second["result"]["score"] == 50
    assert count(context) == 2
    assert post(context, identity).json() == second
    assert context.client.responses.parse.await_count == 2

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
    assert context.client.responses.parse.await_count == 2
    assert context.http.get(f"/api/pdf/{identity}").status_code == 200
    context.app.dependency_overrides[get_scrape_session_factory] = lambda: context.factory
    assert context.http.get(f"/api/pdf/{identity}/scrape").status_code == 200


def test_missing_credentials_only_affect_cache_misses(context):
    identity = seed_document(context)
    context.analysis = generated()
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
    context.client.responses.parse.assert_awaited_once()


@pytest.mark.parametrize("change", ["job", "text", "scrape", "source_timestamp", "model", "prompt", "schema"])
def test_cache_invalidates_changed_input_or_version(context, change, github_profile_payload, linkedin_payload):
    identity = seed_document(context)
    source_ids = seed_sources(context, identity, github_profile_payload, linkedin_payload)
    context.analysis = generated()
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
            context.factory, lambda: AIService(OpenAIProvider(context.client, "test-model")),
            model_name="test-model",
            evaluation_prompt_version="2" if change == "prompt" else "1",
            evaluation_schema_version="2" if change == "schema" else "1",
        )
    second = post(context, identity, job=job)
    assert second.status_code == 200, second.text
    assert second.json()["id"] != first["id"]
    assert count(context) == 2
    assert context.client.responses.parse.await_count == 2


def test_unknown_assessment_persists_null_score_and_coverage(context):
    identity = seed_document(context)
    context.analysis = generated("Rust", status="unknown")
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
    context.analysis = generated()
    saved = post(context, identity).json()
    if failure in {"exception", "timeout"}:
        context.failure = (TimeoutError if failure == "timeout" else RuntimeError)("secret-candidate-and-token")
    elif failure == "malformed":
        context.analysis = CandidateEvaluation.model_construct(criteria=[], summary="Invalid")
    elif failure == "weights":
        context.analysis.criteria[0].weight = 99
    else:
        context.analysis.criteria[0].evidence[0].quote = "Invented qualification"
    response = post(context, identity, refresh=True)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "AI_EVALUATION_GENERATION_FAILED"
    assert "secret-candidate-and-token" not in response.text + caplog.text
    assert context.http.get(f"/api/pdf/{identity}/evaluations").json() == [saved]
    assert post(context, identity).json() == saved
    assert count(context) == 1
    assert context.client.responses.parse.await_count == 2


@pytest.mark.parametrize("failure, status", [
    (OperationalError("secret SQL", {}, Exception("secret database")), 503),
    (IntegrityError("secret SQL", {}, Exception("secret constraint")), 500),
])
def test_commit_failure_rolls_back_and_never_returns_success(context, failure, status, caplog):
    identity = seed_document(context)
    context.analysis = generated()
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
    context.analysis = generated()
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
    context.client.responses.parse.assert_awaited_once()


def test_missing_documents_evaluations_and_cross_document_access(context):
    identity = seed_document(context)
    other = seed_document(context)
    context.analysis = generated()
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
    context.client.responses.parse.assert_awaited_once()


def test_empty_pdf_rejected_but_cached_profile_only_input_is_valid(context, github_profile_payload, linkedin_payload):
    identity = seed_document(context, text=" \n ")
    response = post(context, identity)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "AI_INVALID_CANDIDATE_CONTEXT"
    context.client.responses.parse.assert_not_awaited()
    source_ids = seed_sources(context, identity, github_profile_payload, linkedin_payload)
    context.analysis = generated(link_id=source_ids[0])
    response = post(context, identity)
    assert response.status_code == 200, response.text
    assert response.json()["candidate_context"]["pdf_text"] == ""
    assert count(context) == 1
