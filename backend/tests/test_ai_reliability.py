import asyncio
from copy import deepcopy
import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, sentinel
from uuid import uuid4

import httpx2
from openai import AsyncOpenAI, DefaultAsyncHttpxClient, Timeout
from pydantic import ValidationError
import pytest

from ai.context import CandidateContextBuilder
from ai.exceptions import (
    AIEvaluationProviderError, AIEvaluationRateLimitError, AIEvaluationSemanticValidationError,
    AIEvaluationStructuredOutputError, AIEvaluationTimeoutError, AIUnavailableError,
)
from ai.adapters.openai import OpenAIProvider
from ai.provider import AIProviderError, safe_request_id
from ai.schemas import CandidateContext
from ai.service import AIService
from ai.workflow import DocumentAIWorkflow
from core.config import Settings
from tests.test_evaluation_repository import evaluation


TIMEOUT_FIELDS = [
    "ai_connect_timeout_seconds", "ai_read_timeout_seconds", "ai_write_timeout_seconds",
    "ai_pool_timeout_seconds", "ai_generation_deadline_seconds",
]


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for field in ["ai_max_retries", *TIMEOUT_FIELDS]:
        monkeypatch.delenv(field.upper(), raising=False)


def payload_for(stage):
    if stage == "EvaluationRubric":
        return {"criteria": [{
            "criterion_id": "python", "name": "Python", "description": "Use Python",
            "weight": 100, "required": True,
        }]}
    assert stage == "CandidateAssessment"
    return {"assessments": [{
        "criterion_id": "python", "status": "met", "explanation": "Source evidence.",
        "evidence": [{"source": "pdf", "link_id": None, "quote": "Python"}],
    }], "summary": "Evidence-based evaluation."}


def stage_for(request):
    assert request.url.host == "mock.invalid"
    return json.loads(request.content)["text"]["format"]["name"]


def completed_response(request, *, payload=None, request_id="req_test", status="completed", content=None):
    if payload is None:
        payload = payload_for(stage_for(request))
    if content is None:
        content = {"type": "output_text", "text": json.dumps(payload), "annotations": []}
    return httpx2.Response(200, request=request, headers={"x-request-id": request_id}, json={
        "id": "resp_synthetic", "object": "response", "created_at": 0, "model": "test-model",
        "status": status, "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
        "output": [] if status == "incomplete" else [{
            "id": "msg_synthetic", "type": "message", "role": "assistant",
            "status": "completed", "content": [content],
        }],
    })


def error_response(request, status, *, request_id="req_failure", retry_after="0.001"):
    return httpx2.Response(status, request=request, headers={
        "x-request-id": request_id, "retry-after": retry_after,
    }, json={"error": {"message": "PRIVATE_PROVIDER_TOKEN", "type": "synthetic_error"}})


def client_for(handler, *, retries=0, timeout=None):
    return AsyncOpenAI(
        api_key="test-only-key", base_url="https://mock.invalid/v1", max_retries=retries,
        timeout=timeout or Timeout(connect=5, read=60, write=10, pool=5),
        http_client=DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)),
    )


def workflow_for(client, monkeypatch, *, deadline: float = 90, limiter=None):
    candidate = CandidateContext(document_id=uuid4(), pdf_text="Python PRIVATE_CANDIDATE")
    builder = Mock(spec=CandidateContextBuilder)
    builder.build_async = AsyncMock(return_value=candidate)
    sessions = Mock(side_effect=AssertionError("Transport tests must not open database sessions"))
    limiter = limiter if limiter is not None else asyncio.BoundedSemaphore(4)
    generation = Mock(return_value=AIService(OpenAIProvider(client, "test-model", limiter=limiter)))
    workflow = DocumentAIWorkflow(
        sessions, generation, model_name="test-model", context_builder=builder,
        generation_deadline_seconds=deadline,
    )
    cache = Mock(return_value=None)
    persist = Mock(return_value=sentinel.saved)
    monkeypatch.setattr(workflow, "_read_evaluation_cache", cache)
    monkeypatch.setattr(workflow, "_persist_evaluation", persist)
    return SimpleNamespace(
        workflow=workflow, candidate=candidate, generation=generation,
        cache=cache, persist=persist, sessions=sessions,
    )


def test_benchmark_defaults_and_environment_configuration(monkeypatch):
    settings = Settings(database_url="sqlite://")
    assert settings.ai_max_retries == 1
    assert [getattr(settings, field) for field in TIMEOUT_FIELDS] == [5, 60, 10, 5, 90]
    for index, field in enumerate(TIMEOUT_FIELDS, start=1):
        monkeypatch.setenv(field.upper(), str(index / 10))
    monkeypatch.setenv("AI_MAX_RETRIES", "0")
    configured = Settings(database_url="sqlite://")
    assert configured.ai_max_retries == 0
    assert [getattr(configured, field) for field in TIMEOUT_FIELDS] == [0.1, 0.2, 0.3, 0.4, 0.5]


@pytest.mark.parametrize("field", TIMEOUT_FIELDS)
@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf"), -float("inf")])
def test_timeouts_and_deadline_must_be_positive_and_finite(field, value):
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite://", **{field: value})


def test_transport_receives_all_explicit_timeouts_and_logs_safe_stage_metrics(monkeypatch, caplog):
    requests = []

    async def handler(request):
        requests.append(request)
        assert request.extensions["timeout"] == {"connect": 1, "read": 2, "write": 3, "pool": 4}
        return completed_response(request, request_id=f"req_stage_{len(requests)}")

    async def run():
        async with client_for(handler, timeout=Timeout(connect=1, read=2, write=3, pool=4)) as client:
            state = workflow_for(client, monkeypatch)
            assert await state.workflow.evaluate_document(state.candidate.document_id, "PRIVATE_JOB Python") is sentinel.saved
            state.persist.assert_called_once()
            assert state.persist.call_args.args[-1].score == 100
            state.sessions.assert_not_called()

    with caplog.at_level(logging.INFO, logger="ai"):
        asyncio.run(run())
    assert [stage_for(request) for request in requests] == ["EvaluationRubric", "CandidateAssessment"]
    records = [record for record in caplog.records if record.name.startswith("ai.")]
    assert len(records) == 3
    assert "stage=rubric" in records[0].getMessage()
    assert "request_id=req_stage_1" in records[0].getMessage()
    assert "stage=assessment" in records[1].getMessage()
    assert "request_id=req_stage_2" in records[1].getMessage()
    assert all("duration_ms=" in record.getMessage() for record in records)
    assert all("category=succeeded" in record.getMessage() for record in records)
    assert all(record.exc_info is None and record.stack_info is None for record in records)
    assert "PRIVATE_" not in caplog.text and "test-only-key" not in caplog.text


@pytest.mark.parametrize("retries", [0, 1, 2])
@pytest.mark.parametrize("status, error", [(429, AIEvaluationRateLimitError), (500, AIEvaluationProviderError)])
def test_only_sdk_retries_are_used_and_exhausted_errors_keep_categories(monkeypatch, caplog, retries, status, error):
    requests = []

    async def handler(request):
        requests.append(request)
        return error_response(request, status, request_id=f"req_attempt_{len(requests)}")

    async def run():
        async with client_for(handler, retries=retries) as client:
            state = workflow_for(client, monkeypatch)
            with pytest.raises(error):
                await state.workflow.evaluate_document(state.candidate.document_id, "Python")
            state.persist.assert_not_called()
            state.sessions.assert_not_called()

    asyncio.run(run())
    assert len(requests) == retries + 1
    assert all(stage_for(request) == "EvaluationRubric" for request in requests)
    assert f"request_id=req_attempt_{len(requests)}" in caplog.text
    assert "PRIVATE_PROVIDER_TOKEN" not in caplog.text


def test_transient_sdk_retry_can_succeed_then_run_the_assessment_once(monkeypatch):
    stages = []

    async def handler(request):
        stages.append(stage_for(request))
        if len(stages) == 1:
            return error_response(request, 500)
        return completed_response(request)

    async def run():
        settings = Settings(database_url="sqlite://")
        async with client_for(handler, retries=settings.ai_max_retries) as client:
            state = workflow_for(client, monkeypatch)
            assert await state.workflow.evaluate_document(state.candidate.document_id, "Python") is sentinel.saved
            state.persist.assert_called_once()

    asyncio.run(run())
    assert stages == ["EvaluationRubric", "EvaluationRubric", "CandidateAssessment"]


@pytest.mark.parametrize("timeout_type", [httpx2.ConnectTimeout, httpx2.ReadTimeout, httpx2.WriteTimeout, httpx2.PoolTimeout])
@pytest.mark.parametrize("retries", [0, 1])
def test_all_sdk_transport_timeouts_map_to_generation_timeout(monkeypatch, timeout_type, retries):
    requests = []

    async def handler(request):
        requests.append(request)
        raise timeout_type("PRIVATE_TIMEOUT_DETAILS", request=request)

    async def run():
        async with client_for(handler, retries=retries) as client:
            state = workflow_for(client, monkeypatch)
            with pytest.raises(AIEvaluationTimeoutError) as caught:
                await state.workflow.evaluate_document(state.candidate.document_id, "Python")
            assert caught.value.status_code == 504
            state.persist.assert_not_called()

    asyncio.run(run())
    assert len(requests) == retries + 1


def test_sdk_semantic_failure_logs_only_safe_categories_and_controlled_diagnostics(monkeypatch, caplog):
    async def handler(request):
        payload = payload_for(stage_for(request))
        payload["criteria"][0]["name"] = "PRIVATE_RUBRIC"
        payload["criteria"][0]["weight"] = 99
        return completed_response(request, payload=payload)

    async def run():
        async with client_for(handler, retries=1) as client:
            state = workflow_for(client, monkeypatch)
            state.generation.return_value = AIService(
                OpenAIProvider(client, "test-model", limiter=asyncio.BoundedSemaphore(4)), development_diagnostics=True,
            )
            with pytest.raises(AIEvaluationSemanticValidationError):
                await state.workflow.evaluate_document(state.candidate.document_id, "PRIVATE_JOB")
            state.persist.assert_not_called()

    with caplog.at_level(logging.INFO, logger="ai"):
        asyncio.run(run())
    assert "category=semantic_validation" in caplog.text
    assert "evaluation_invalid_weight_total" in caplog.text
    assert "evaluation_provider_failed" not in caplog.text
    assert "PRIVATE_" not in caplog.text
    assert all(record.exc_info is None and record.stack_info is None for record in caplog.records)


def test_one_deadline_covers_both_stages_instead_of_resetting_per_stage(monkeypatch, caplog):
    stages = []

    async def handler(request):
        stages.append(stage_for(request))
        # The first stage consumes part of the shared budget. The second stage
        # would fit within a fresh budget but cannot finish within the remainder.
        await asyncio.sleep(0.06 if len(stages) == 1 else 0.07)
        return completed_response(request)

    async def run():
        async with client_for(handler) as client:
            state = workflow_for(client, monkeypatch, deadline=0.1)
            with pytest.raises(AIEvaluationTimeoutError):
                await state.workflow.evaluate_document(state.candidate.document_id, "Python")
            state.persist.assert_not_called()
            state.sessions.assert_not_called()

    asyncio.run(run())
    assert stages == ["EvaluationRubric", "CandidateAssessment"]
    assert "category=timeout" in caplog.text


def test_deadline_includes_sdk_retry_backoff_without_starting_a_new_budget(monkeypatch):
    requests = []

    async def handler(request):
        requests.append(request)
        return error_response(request, 429, retry_after="1")

    async def run():
        async with client_for(handler, retries=1) as client:
            state = workflow_for(client, monkeypatch, deadline=0.03)
            with pytest.raises(AIEvaluationTimeoutError):
                await state.workflow.evaluate_document(state.candidate.document_id, "Python")
            state.persist.assert_not_called()

    asyncio.run(run())
    assert len(requests) == 1


@pytest.mark.parametrize("stage", ["EvaluationRubric", "CandidateAssessment"])
def test_external_cancellation_propagates_during_either_stage(monkeypatch, stage, caplog):
    stages = []

    async def run():
        waiting = asyncio.Event()

        async def handler(request):
            stages.append(stage_for(request))
            if stages[-1] == stage:
                waiting.set()
                await asyncio.Future()
            return completed_response(request)

        async with client_for(handler, retries=1) as client:
            state = workflow_for(client, monkeypatch)
            task = asyncio.create_task(state.workflow.evaluate_document(state.candidate.document_id, "Python"))
            try:
                await asyncio.wait_for(waiting.wait(), timeout=1)
            finally:
                task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            state.persist.assert_not_called()
            state.sessions.assert_not_called()

    with caplog.at_level(logging.INFO, logger="ai"):
        asyncio.run(run())
    assert stages == (["EvaluationRubric"] if stage == "EvaluationRubric" else ["EvaluationRubric", "CandidateAssessment"])
    assert "category=cancelled" in caplog.text
    assert "category=timeout" not in caplog.text


@pytest.mark.parametrize("cancel_externally", [False, True])
def test_suppressed_cancellation_cannot_persist_a_late_result(monkeypatch, evaluation, cancel_externally):
    async def run():
        state = workflow_for(None, monkeypatch, deadline=90 if cancel_externally else 0.01)
        waiting = asyncio.Event()

        async def generate(*args):
            waiting.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                return evaluation

        service = Mock(spec=AIService)
        service.evaluate_candidate = AsyncMock(side_effect=generate)
        state.generation.return_value = service
        task = asyncio.create_task(state.workflow.evaluate_document(state.candidate.document_id, "Python"))
        await asyncio.wait_for(waiting.wait(), timeout=1)
        if cancel_externally:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel_externally else AIEvaluationTimeoutError):
            await task
        state.persist.assert_not_called()

    asyncio.run(run())


@pytest.mark.parametrize("kind, expected, calls", [
    ("json", AIEvaluationStructuredOutputError, 1), ("schema", AIEvaluationStructuredOutputError, 1),
    ("refusal", AIEvaluationStructuredOutputError, 1), ("incomplete", AIEvaluationStructuredOutputError, 1),
    ("weights", AIEvaluationSemanticValidationError, 1), ("duplicates", AIEvaluationSemanticValidationError, 1),
    ("references", AIEvaluationSemanticValidationError, 2), ("evidence", AIEvaluationSemanticValidationError, 2),
])
def test_output_and_semantic_failures_are_distinct_and_never_retried(monkeypatch, kind, expected, calls):
    stages = []

    async def handler(request):
        stage = stage_for(request)
        stages.append(stage)
        payload = payload_for(stage)
        if stage == "EvaluationRubric":
            if kind == "json":
                return completed_response(request, content={"type": "output_text", "text": "{PRIVATE_INVALID_JSON", "annotations": []})
            if kind == "schema":
                payload = {"PRIVATE_FIELD": "PRIVATE_TOKEN"}
            elif kind == "refusal":
                return completed_response(request, content={"type": "refusal", "refusal": "PRIVATE_REFUSAL"})
            elif kind == "incomplete":
                return completed_response(request, status="incomplete")
            elif kind == "weights":
                payload["criteria"][0]["weight"] = 99
            elif kind == "duplicates":
                payload["criteria"][0]["weight"] = 50
                payload["criteria"].append(deepcopy(payload["criteria"][0]))
        elif kind == "references":
            payload["assessments"][0]["criterion_id"] = "unknown"
        elif kind == "evidence":
            payload["assessments"][0]["evidence"][0]["quote"] = "PRIVATE_INVENTED_QUOTE"
        return completed_response(request, payload=payload)

    async def run():
        async with client_for(handler, retries=1) as client:
            state = workflow_for(client, monkeypatch)
            with pytest.raises(expected):
                await state.workflow.evaluate_document(state.candidate.document_id, "Python")
            state.persist.assert_not_called()

    asyncio.run(run())
    assert len(stages) == calls


def test_cache_hit_works_without_credentials_and_outside_generation_deadline(monkeypatch):
    async def run():
        state = workflow_for(None, monkeypatch, deadline=0.001)
        state.generation.side_effect = AIUnavailableError()

        async def read_context(document_id):
            await asyncio.sleep(0.01)
            return state.candidate

        state.workflow._context.build_async = AsyncMock(side_effect=read_context)
        state.cache.return_value = sentinel.cached
        assert await state.workflow.evaluate_document(state.candidate.document_id, "Python") is sentinel.cached
        state.generation.assert_not_called()
        state.persist.assert_not_called()
        state.sessions.assert_not_called()

    asyncio.run(run())


@pytest.mark.parametrize("value", [None, "PRIVATE_TOKEN", "req_private\nPII", "req_" + "x" * 129])
def test_request_ids_reject_arbitrary_or_unbounded_values(value):
    assert safe_request_id(value) is None
    assert AIProviderError("provider", request_id=value).request_id is None
    assert safe_request_id("req_abc-123_xyz") == "req_abc-123_xyz"
