import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import pytest

from ai.dependencies import (
    get_ai_generation_factory, get_ai_session_factory, get_candidate_context_builder,
    get_document_ai_workflow,
)
from ai.exceptions import (
    AIEvaluationNotFoundError, AIEvaluationProviderError, AIEvaluationRateLimitError,
    AIEvaluationSemanticValidationError, AIEvaluationStructuredOutputError, AIEvaluationTimeoutError,
    AIInvalidCandidateContextError,
    AIInvalidJobDescriptionError, AIUnavailableError,
    AIAssessmentInputTooLargeError, AIRubricInputTooLargeError,
)
from ai.repository import hash_source_text
from ai.router import router
from ai.schemas import CandidateContext, DocumentEvaluationRead, EvaluateDocumentRequest
from ai.workflow import DocumentAIWorkflow
from core.config import Settings
from core.exception_handlers import register_exception_handlers
from pdf.exceptions import PDFDatabaseUnavailableError, PDFNotFoundError, PDFPersistenceError
from tests.test_evaluation_repository import evaluation


@pytest.fixture
def context(evaluation):
    app = FastAPI()
    app.include_router(router, prefix="/api")
    register_exception_handlers(app)
    identity = uuid4()
    candidate = CandidateContext(document_id=identity, pdf_text="Python")
    saved = DocumentEvaluationRead(
        id=uuid4(), document_id=identity, job_description="Python developer", result=evaluation,
        candidate_context=candidate, job_description_hash=hash_source_text("Python developer"),
        context_hash=hash_source_text(candidate.to_json()), model_name="test-model", prompt_version="1",
        schema_version="1", created_at=datetime(2026, 11, 11, tzinfo=timezone.utc),
    )
    workflow = Mock(spec=DocumentAIWorkflow)
    workflow.evaluate_document.return_value = saved
    workflow.list_evaluations.return_value = [saved]
    workflow.get_evaluation.return_value = saved
    app.dependency_overrides[get_document_ai_workflow] = lambda: workflow
    guard = Mock(side_effect=AssertionError("Overridden routes must not construct providers or sessions"))
    app.dependency_overrides[get_ai_generation_factory] = guard
    app.dependency_overrides[get_ai_session_factory] = guard
    with TestClient(app, raise_server_exceptions=False) as client:
        yield SimpleNamespace(app=app, client=client, workflow=workflow, saved=saved)
    guard.assert_not_called()


@pytest.mark.parametrize("refresh", [False, True])
def test_post_calls_workflow_once_with_normalized_request(context, refresh):
    response = context.client.post(f"/api/pdf/{context.saved.document_id}/evaluations", json={
        "job_description": "  Python developer \n", "refresh": refresh,
    })
    assert response.status_code == 200
    assert response.json() == context.saved.model_dump(mode="json")
    context.workflow.evaluate_document.assert_awaited_once_with(
        context.saved.document_id, "Python developer", refresh=refresh,
    )
    context.workflow.list_evaluations.assert_not_awaited()
    context.workflow.get_evaluation.assert_not_awaited()


def test_post_default_refresh_and_get_responses(context):
    base = f"/api/pdf/{context.saved.document_id}/evaluations"
    assert context.client.post(base, json={"job_description": "Python developer"}).status_code == 200
    context.workflow.evaluate_document.assert_awaited_once_with(
        context.saved.document_id, "Python developer", refresh=False,
    )
    assert context.client.get(base).json() == [context.saved.model_dump(mode="json")]
    assert context.client.get(f"{base}/{context.saved.id}").json() == context.saved.model_dump(mode="json")
    context.workflow.list_evaluations.assert_awaited_once_with(context.saved.document_id)
    context.workflow.get_evaluation.assert_awaited_once_with(context.saved.document_id, context.saved.id)
    assert context.workflow.evaluate_document.await_count == 1


@pytest.mark.parametrize("body", [
    {}, {"job_description": ""}, {"job_description": " \n "}, {"job_description": None},
    {"job_description": 42}, {"job_description": []}, [], "invalid-secret-body",
    {"job_description": "Python", "refresh": "true"},
    {"job_description": "Python", "extra": "secret-field"},
])
def test_invalid_bodies_use_controlled_error_envelope(context, body):
    response = context.client.post(f"/api/pdf/{context.saved.document_id}/evaluations", json=body)
    assert response.status_code == 422
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message", "details"}
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    assert "secret" not in response.text
    context.workflow.evaluate_document.assert_not_awaited()


def test_missing_body_and_malformed_json_do_not_execute_workflow(context):
    base = f"/api/pdf/{context.saved.document_id}/evaluations"
    for response in [context.client.post(base), context.client.post(
        base, content="{secret-malformed-json", headers={"Content-Type": "application/json"},
    )]:
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
        assert "secret" not in response.text
    context.workflow.evaluate_document.assert_not_awaited()


@pytest.mark.parametrize("method, document_id, suffix", [
    ("post", "invalid", ""), ("get", "invalid", ""), ("get", "invalid", f"/{uuid4()}"),
    ("get", str(uuid4()), "/invalid"),
])
def test_invalid_uuids(context, method, document_id, suffix):
    arguments = {"json": {"job_description": "Python"}} if method == "post" else {}
    response = getattr(context.client, method)(f"/api/pdf/{document_id}/evaluations{suffix}", **arguments)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    context.workflow.evaluate_document.assert_not_awaited()
    context.workflow.list_evaluations.assert_not_awaited()
    context.workflow.get_evaluation.assert_not_awaited()


@pytest.mark.parametrize("error, status", [
    (PDFNotFoundError, 404), (AIInvalidJobDescriptionError, 422),
    (AIInvalidCandidateContextError, 422), (AIUnavailableError, 503),
    (AIEvaluationProviderError, 502), (AIEvaluationRateLimitError, 429),
    (AIEvaluationStructuredOutputError, 502), (AIEvaluationSemanticValidationError, 502),
    (AIEvaluationTimeoutError, 504), (PDFDatabaseUnavailableError, 503), (PDFPersistenceError, 500),
    (AIRubricInputTooLargeError, 413), (AIAssessmentInputTooLargeError, 413),
])
def test_post_application_error_mapping(context, error, status):
    context.workflow.evaluate_document.side_effect = error("secret-internal-details")
    response = context.client.post(f"/api/pdf/{context.saved.document_id}/evaluations", json={"job_description": "Python"})
    assert response.status_code == status
    assert response.json()["error"] == {"code": error.code, "message": error.message, "details": []}
    assert "secret" not in response.text


def test_missing_evaluation_mapping_and_empty_list(context):
    context.workflow.list_evaluations.return_value = []
    assert context.client.get(f"/api/pdf/{context.saved.document_id}/evaluations").json() == []
    context.workflow.get_evaluation.side_effect = AIEvaluationNotFoundError()
    response = context.client.get(f"/api/pdf/{context.saved.document_id}/evaluations/{uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "AI_EVALUATION_NOT_FOUND"
    context.workflow.evaluate_document.assert_not_awaited()


def test_response_serialization_failure_does_not_retry_generation(context):
    context.workflow.evaluate_document.return_value = {"result": "invalid"}
    response = context.client.post(f"/api/pdf/{context.saved.document_id}/evaluations", json={"job_description": "Python"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    context.workflow.evaluate_document.assert_awaited_once()


def test_dependencies_construct_without_sessions_clients_or_credentials(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    settings = Settings(database_url="sqlite://", openai_api_key=None)
    sessions = Mock(side_effect=AssertionError("Construction must not open a session"))
    app = FastAPI()
    app.state.openai_client = None
    request = Request({"type": "http", "app": app})
    generation = get_ai_generation_factory(request, settings)
    builder = get_candidate_context_builder(sessions)
    workflow = get_document_ai_workflow(sessions, generation, settings, builder)
    assert isinstance(workflow, DocumentAIWorkflow)
    sessions.assert_not_called()
    with pytest.raises(AIUnavailableError):
        generation()
    sessions.assert_not_called()


@pytest.mark.parametrize("job", ["", " \n", None])
def test_direct_workflow_rejects_invalid_job_before_context_or_db(job):
    sessions, generation, builder = Mock(), Mock(), Mock()
    workflow = DocumentAIWorkflow(sessions, generation, model_name="test", context_builder=builder)
    with pytest.raises(AIInvalidJobDescriptionError):
        asyncio.run(workflow.evaluate_document(uuid4(), job))
    sessions.assert_not_called()
    generation.assert_not_called()
    builder.build_async.assert_not_called()


def test_request_normalization_preserves_internal_whitespace():
    assert EvaluateDocumentRequest(job_description="  Python\n  PostgreSQL  ").job_description == "Python\n  PostgreSQL"


def test_new_endpoints_and_existing_routes_registered_in_openapi():
    from main import app

    schema = app.openapi()
    base = schema["paths"]["/api/pdf/{document_id}/evaluations"]
    assert {"413", "429", "502", "504"} <= set(base["post"]["responses"])
    assert base["post"]["operationId"] == "evaluate_pdf_candidate"
    assert base["get"]["operationId"] == "list_pdf_evaluations"
    detail = schema["paths"]["/api/pdf/{document_id}/evaluations/{evaluation_id}"]["get"]
    assert detail["operationId"] == "get_pdf_evaluation"
    assert base["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/EvaluateDocumentRequest")
    assert base["get"]["responses"]["200"]["content"]["application/json"]["schema"]["type"] == "array"
    for operation in [base["post"], base["get"], detail]:
        assert operation["tags"] == ["AI"]
        assert {"200", "404", "422", "500", "503"} <= set(operation["responses"])
    assert {"/api/pdf", "/api/pdf/{document_id}/scrape", "/api/upload-pdf"} <= set(schema["paths"])
    assert "/api/pdf/{document_id}/analyze" not in schema["paths"]
    assert "/api/pdf/{document_id}/analysis" not in schema["paths"]
    assert not {"CVAnalysis", "DocumentAIAnalysisRead", "AnalyzeDocumentRequest"} & set(
        schema["components"]["schemas"]
    )


@pytest.mark.parametrize("method, suffix", [("post", "analyze"), ("get", "analysis")])
def test_retired_cv_routes_return_404_without_calling_services(context, method, suffix):
    response = getattr(context.client, method)(f"/api/pdf/{context.saved.document_id}/{suffix}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "HTTP_404"
    context.workflow.evaluate_document.assert_not_awaited()
    context.workflow.list_evaluations.assert_not_awaited()
    context.workflow.get_evaluation.assert_not_awaited()
