from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from ai.dependencies import get_ai_generation_factory, get_document_ai_workflow
from ai.exceptions import AIAnalysisNotFoundError, AIEmptyTextError, AIGenerationError, AIUnavailableError
from ai.router import router
from ai.output_schemas import CandidateIdentity, CVAnalysis
from ai.schemas import DocumentAIAnalysisRead
from ai.workflow import DocumentAIWorkflow
from core.exception_handlers import register_exception_handlers
from pdf.exceptions import PDFDatabaseUnavailableError, PDFNotFoundError, PDFPersistenceError


@pytest.fixture
def context():
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router, prefix="/api")
    result = DocumentAIAnalysisRead(
        id=uuid4(), document_id=uuid4(), result=CVAnalysis(identity=CandidateIdentity(name="Alice")),
        source_hash="a" * 64, model_name="test-model", prompt_version="1", schema_version="1",
        created_at=datetime(2026, 11, 10, tzinfo=timezone.utc),
    )
    workflow = Mock(spec=DocumentAIWorkflow)
    workflow.analyze_document.return_value = result
    workflow.get_latest_analysis.return_value = result
    guard = Mock(side_effect=AssertionError("Unexpected provider construction"))
    app.dependency_overrides[get_document_ai_workflow] = lambda: workflow
    app.dependency_overrides[get_ai_generation_factory] = guard
    with TestClient(app, raise_server_exceptions=False) as client:
        yield SimpleNamespace(app=app, client=client, workflow=workflow, result=result)
    guard.assert_not_called()


@pytest.mark.parametrize("body, refresh", [(None, False), ({}, False), ({"refresh": False}, False), ({"refresh": True}, True)])
def test_post_awaits_workflow_once_and_returns_persisted_metadata(context, body, refresh):
    url = f"/api/pdf/{context.result.document_id}/analyze"
    response = context.client.post(url) if body is None else context.client.post(url, json=body)

    assert response.status_code == 200
    assert response.json() == context.result.model_dump(mode="json")
    context.workflow.analyze_document.assert_awaited_once_with(context.result.document_id, refresh=refresh)
    context.workflow.get_latest_analysis.assert_not_awaited()


def test_get_uses_only_read_workflow(context):
    response = context.client.get(f"/api/pdf/{context.result.document_id}/analysis")

    assert response.status_code == 200
    assert response.json() == context.result.model_dump(mode="json")
    assert response.json()["created_at"] == "2026-11-10T00:00:00Z"
    context.workflow.get_latest_analysis.assert_awaited_once_with(context.result.document_id)
    context.workflow.analyze_document.assert_not_awaited()


@pytest.mark.parametrize("method, suffix", [("post", "analyze"), ("get", "analysis")])
def test_invalid_document_uuid_has_existing_error_envelope(context, method, suffix):
    response = getattr(context.client, method)(f"/api/pdf/not-a-uuid/{suffix}")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    context.workflow.analyze_document.assert_not_awaited()
    context.workflow.get_latest_analysis.assert_not_awaited()


@pytest.mark.parametrize("body", [[], "secret-invalid-body", {"refresh": []}, {"refresh": "invalid-secret"}])
def test_invalid_post_body_is_rejected_without_invoking_workflow(context, body):
    response = context.client.post(f"/api/pdf/{context.result.document_id}/analyze", json=body)

    assert response.status_code == 422
    error = response.json()["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == "REQUEST_VALIDATION_FAILED"
    assert "secret" not in response.text
    context.workflow.analyze_document.assert_not_awaited()


@pytest.mark.parametrize("error, status, code", [
    (PDFNotFoundError, 404, "PDF_NOT_FOUND"),
    (AIAnalysisNotFoundError, 404, "AI_ANALYSIS_NOT_FOUND"),
    (AIEmptyTextError, 422, "AI_EMPTY_TEXT"),
    (AIUnavailableError, 503, "AI_UNAVAILABLE"),
    (AIGenerationError, 502, "AI_GENERATION_FAILED"),
    (PDFDatabaseUnavailableError, 503, "PDF_DATABASE_UNAVAILABLE"),
    (PDFPersistenceError, 500, "PDF_PERSISTENCE_FAILED"),
])
@pytest.mark.parametrize("method, suffix, operation", [
    ("post", "analyze", "analyze_document"), ("get", "analysis", "get_latest_analysis"),
])
def test_application_errors_use_existing_http_mapping(context, error, status, code, method, suffix, operation):
    getattr(context.workflow, operation).side_effect = error()
    response = getattr(context.client, method)(f"/api/pdf/{context.result.document_id}/{suffix}")

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["details"] == []


def test_response_failure_does_not_retry_generation(context):
    context.workflow.analyze_document.return_value = {"result": "invalid"}
    response = context.client.post(f"/api/pdf/{context.result.document_id}/analyze", json={})

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    context.workflow.analyze_document.assert_awaited_once()


def test_routes_registered_in_application_openapi():
    from main import app

    schema = app.openapi()
    post = schema["paths"]["/api/pdf/{document_id}/analyze"]["post"]
    get = schema["paths"]["/api/pdf/{document_id}/analysis"]["get"]
    assert post["operationId"] == "analyze_pdf_document"
    assert get["operationId"] == "get_pdf_analysis"
    for operation in (post, get):
        assert operation["tags"] == ["AI"]
        assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/DocumentAIAnalysisRead")
        assert {"404", "422", "500", "503"} <= set(operation["responses"])
    assert post["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/AnalyzeDocumentRequest")
    assert {"/api/upload-pdf", "/api/pdf", "/api/pdf/{document_id}", "/api/pdf/{document_id}/scrape"} <= set(schema["paths"])
