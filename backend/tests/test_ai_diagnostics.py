import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from ai.context import CandidateContextBuilder
from ai.provider import AIProviderError
from ai.dependencies import get_ai_generation_factory, get_ai_service, get_document_ai_workflow
from ai.router import router
from ai.schemas import CandidateContext, CandidateEvaluation
from ai.service import AIService
from ai.workflow import DocumentAIWorkflow
from core.config import Settings
from core.exception_handlers import register_exception_handlers
from tests.conftest import evaluation_stage_outputs


def candidate():
    return CandidateContext(document_id=uuid4(), pdf_text="Python PRIVATE_CANDIDATE")


def generated(weight=100):
    return CandidateEvaluation.model_validate({
        "criteria": [{
            "criterion_id": "PRIVATE_CRITERION", "name": "Python", "description": "Use Python",
            "weight": weight, "required": True, "status": "met", "explanation": "PRIVATE_EXPLANATION",
            "evidence": [{"source": "pdf", "link_id": None, "quote": "Python"}],
        }], "summary": "PRIVATE_RESPONSE",
    })


def failing_provider(failure):
    provider = Mock()
    output = generated()
    if failure == "provider":
        provider.generate_structured = AsyncMock(side_effect=RuntimeError("PRIVATE_TOKEN"))
        return provider
    if failure == "provider_schema":
        try:
            CandidateEvaluation.model_validate({"summary": "PRIVATE_TOKEN"})
        except ValidationError as error:
            provider.generate_structured = AsyncMock(side_effect=error)
        return provider
    if failure == "rubric":
        output = CandidateEvaluation.model_construct(criteria=[], summary="PRIVATE_RESPONSE")
    elif failure == "duplicate":
        output = generated(weight=50)
        output.criteria.append(output.criteria[0].model_copy(deep=True))
    elif failure == "weights":
        output = generated(weight=99)
    elif failure == "evidence":
        output.criteria[0].evidence[0].quote = "PRIVATE_FABRICATED_EVIDENCE"
    provider.generate_structured = AsyncMock(side_effect=evaluation_stage_outputs(output))
    return provider


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("failure, code", [
    ("provider", "evaluation_provider_failed"),
    ("provider_schema", "evaluation_provider_response_invalid"),
    ("rubric", "evaluation_invalid_rubric"),
    ("duplicate", "evaluation_duplicate_criterion_id"),
    ("weights", "evaluation_invalid_weight_total"),
    ("evidence", "evaluation_evidence_mismatch"),
])
def test_diagnostics_are_opt_in_and_do_not_expose_sensitive_values(caplog, failure, code, enabled):
    provider = failing_provider(failure)
    with caplog.at_level(logging.WARNING, logger="ai.service"):
        with pytest.raises((ValueError, RuntimeError)):
            asyncio.run(AIService(provider, development_diagnostics=enabled).evaluate_candidate(
                "PRIVATE_JOB Python developer", candidate(),
            ))

    messages = [record.getMessage() for record in caplog.records if record.name == "ai.service"]
    assert messages == ([f"AI development diagnostic: {code}"] if enabled else [])
    assert "PRIVATE_" not in caplog.text
    assert all(record.exc_info is None and record.stack_info is None for record in caplog.records)
    assert provider.generate_structured.await_count == (2 if failure == "evidence" else 1)


def test_success_and_cancellation_do_not_emit_failure_diagnostics(caplog):
    provider = Mock()
    provider.generate_structured = AsyncMock(side_effect=evaluation_stage_outputs(generated()))
    service = AIService(provider, development_diagnostics=True)
    assert asyncio.run(service.evaluate_candidate("Python", candidate())).score == 100
    provider.generate_structured.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(service.evaluate_candidate("Python", candidate()))
    assert "AI development diagnostic" not in caplog.text


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("lazy", [False, True])
def test_settings_reach_direct_and_lazy_generation_dependencies(monkeypatch, caplog, enabled, lazy):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.delenv("AI_DEBUG_DIAGNOSTICS", raising=False)
    assert Settings(database_url="sqlite://").ai_debug_diagnostics is False
    monkeypatch.setenv("AI_DEBUG_DIAGNOSTICS", str(enabled).lower())
    settings = Settings(database_url="sqlite://")
    assert settings.ai_debug_diagnostics is enabled
    provider = failing_provider("provider")
    if lazy:
        client = Mock()
        client.responses = SimpleNamespace(parse=provider.generate_structured)
        client.responses.with_raw_response = SimpleNamespace(parse=client.responses.parse)
        app = FastAPI()
        app.state.openai_client = client
        app.state.ai_generation_limiter = asyncio.BoundedSemaphore(4)
        factory = get_ai_generation_factory(Request({"type": "http", "app": app}), settings)
        provider.generate_structured.assert_not_called()
        service = factory()
    else:
        service = get_ai_service(provider, settings)
    with pytest.raises(AIProviderError if lazy else RuntimeError):
        asyncio.run(service.evaluate_candidate("Python", candidate()))
    assert ("evaluation_provider_failed" in caplog.text) is enabled


def test_public_error_contract_and_no_persistence_are_preserved(caplog):
    context = candidate()
    sessions = Mock(side_effect=AssertionError("Failed generation must not open a write session"))
    builder = Mock(spec=CandidateContextBuilder)
    builder.build_async = AsyncMock(return_value=context)
    provider = failing_provider("evidence")
    workflow = DocumentAIWorkflow(
        sessions, lambda: AIService(provider, development_diagnostics=True),
        model_name="test-model", context_builder=builder,
    )
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.dependency_overrides[get_document_ai_workflow] = lambda: workflow
    register_exception_handlers(app)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(f"/api/pdf/{context.document_id}/evaluations", json={
            "job_description": "PRIVATE_JOB Python", "refresh": True,
        })
    assert response.status_code == 502
    assert response.json() == {"error": {
        "code": "AI_EVALUATION_SEMANTIC_VALIDATION_FAILED",
        "message": "The generated evaluation failed validation.", "details": [],
    }}
    assert "evaluation_evidence_mismatch" in caplog.text
    assert "PRIVATE_" not in caplog.text
    assert "PRIVATE_" not in response.text
    sessions.assert_not_called()
    assert provider.generate_structured.await_count == 2
