import asyncio
import json
import logging
import re
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import httpx2
from pydantic import ValidationError
import pytest

from ai.context import prepare_candidate_context
from ai.exceptions import AIEvaluationStructuredOutputError
from ai.prompts import CANDIDATE_ASSESSMENT_INSTRUCTIONS, RUBRIC_GENERATION_INSTRUCTIONS
from ai.provider import AIInputBudgetError, estimate_request_input_tokens
from ai.schemas import CandidateAssessment, CandidateContext, CandidateEvaluation, EvaluationRubric
from ai.service import AIService
from core.config import Settings
from tests.conftest import evaluation_stage_outputs
from tests.test_ai_context_projection import representative_context
from tests.test_ai_reliability import client_for, completed_response, stage_for, workflow_for
from tests.test_candidate_evaluation import evaluation_payload


BUDGET_FIELDS = {
    "ai_rubric_max_input_tokens": 32768, "ai_rubric_max_output_tokens": 4096,
    "ai_assessment_max_input_tokens": 131072, "ai_assessment_max_output_tokens": 8192,
}


@pytest.fixture(autouse=True)
def isolated_budget_settings(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for field in BUDGET_FIELDS:
        monkeypatch.delenv(field.upper(), raising=False)


def candidate():
    return CandidateContext(document_id=UUID(int=100), pdf_text="Python")


def outputs():
    return evaluation_stage_outputs(CandidateEvaluation.model_validate(evaluation_payload()))


def provider():
    fake = Mock()
    fake.generate_structured = AsyncMock(side_effect=outputs())
    return fake


def rubric_estimate(job="Python role"):
    return estimate_request_input_tokens(
        instructions=RUBRIC_GENERATION_INSTRUCTIONS,
        input_text=f"JOB DESCRIPTION:\n{job.strip()}", output_schema=EvaluationRubric,
    )


def assessment_estimate(context):
    return estimate_request_input_tokens(
        instructions=CANDIDATE_ASSESSMENT_INSTRUCTIONS,
        input_text=f"VALIDATED RUBRIC:\n{outputs()[0].model_dump_json()}\n\nCANDIDATE INFORMATION:\n{context.to_json()}",
        output_schema=CandidateAssessment,
    )


def test_independent_settings_defaults_and_environment_overrides(monkeypatch):
    settings = Settings(database_url="sqlite://")
    for field, expected in BUDGET_FIELDS.items():
        assert getattr(settings, field) == expected
    for index, field in enumerate(BUDGET_FIELDS, start=1):
        monkeypatch.setenv(field.upper(), str(index * 1000))
    configured = Settings(database_url="sqlite://")
    assert [getattr(configured, field) for field in BUDGET_FIELDS] == [1000, 2000, 3000, 4000]


@pytest.mark.parametrize("field", BUDGET_FIELDS)
@pytest.mark.parametrize("value", [0, -1, 1.5, True, None, float("nan"), float("inf")])
def test_invalid_token_budgets_are_rejected(field, value):
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite://", **{field: value})
    with pytest.raises(ValueError):
        AIService(Mock(), **{field.removeprefix("ai_"): value})


def test_estimate_includes_instructions_serialized_unicode_and_schema_overhead():
    text, instructions = '条件 🚀 "quoted"\nPython', "Use complete source input."
    envelope = {
        "instructions": instructions, "input": text,
        "text": {"format": {
            "type": "json_schema", "name": "EvaluationRubric", "strict": True,
            "schema": EvaluationRubric.model_json_schema(),
        }},
    }
    encoded = json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    estimate = estimate_request_input_tokens(instructions=instructions, input_text=text, output_schema=EvaluationRubric)
    assert estimate == len(encoded) + 64
    assert estimate > len(text.encode("utf-8")) + len(instructions.encode("utf-8"))
    assert estimate_request_input_tokens(instructions=instructions * 2, input_text=text, output_schema=EvaluationRubric) > estimate
    assert estimate_request_input_tokens(instructions=instructions, input_text=text, output_schema=CandidateAssessment) != estimate


@pytest.mark.parametrize("delta", [0, -1])
def test_rubric_input_accepts_exact_boundary_and_rejects_one_below_without_calls(delta, caplog):
    job = "  Python role\nPRIVATE_REQUIREMENT  "
    fake = provider()
    limit = rubric_estimate(job) + delta
    service = AIService(fake, rubric_max_input_tokens=limit)
    if delta == 0:
        assert asyncio.run(service.evaluate_candidate(job, candidate())).score == 100
        assert fake.generate_structured.await_count == 2
        assert fake.generate_structured.await_args_list[0].kwargs["input_text"] == f"JOB DESCRIPTION:\n{job.strip()}"
    else:
        with pytest.raises(AIInputBudgetError) as caught:
            asyncio.run(service.evaluate_candidate(job, candidate()))
        assert caught.value.stage == "rubric"
        assert caught.value.estimated_tokens == limit + 1
        fake.generate_structured.assert_not_called()
    assert "PRIVATE_REQUIREMENT" not in caplog.text


@pytest.mark.parametrize("delta", [0, -1])
def test_complete_assessment_budget_is_checked_after_validated_rubric(delta):
    context = candidate()
    fake = provider()
    limit = assessment_estimate(context) + delta
    service = AIService(fake, assessment_max_input_tokens=limit)
    if delta == 0:
        result = asyncio.run(service.evaluate_candidate("Python role", context))
        assert result.score == 100
        assert fake.generate_structured.await_count == 2
        serialized = fake.generate_structured.await_args_list[1].kwargs["input_text"].split("CANDIDATE INFORMATION:\n", 1)[1]
        assert serialized == context.to_json()
    else:
        with pytest.raises(AIInputBudgetError) as caught:
            asyncio.run(service.evaluate_candidate("Python role", context))
        assert caught.value.stage == "assessment"
        assert caught.value.estimated_tokens == limit + 1
        # The projected context fits alone, but including the actual rubric does
        # not. There is no assessment request, repair request, or partial success.
        fake.generate_structured.assert_awaited_once()


def test_guaranteed_oversized_projected_context_is_rejected_before_any_call():
    context = candidate()
    context.pdf_text += "\nPRIVATE_CV" + "🚀" * 10000
    before = context.to_json()
    fake = provider()
    with pytest.raises(AIInputBudgetError) as caught:
        asyncio.run(AIService(fake, assessment_max_input_tokens=10000).evaluate_candidate("Python", context))
    assert caught.value.stage == "assessment"
    assert context.to_json() == before
    fake.generate_structured.assert_not_called()


def test_projection_occurs_before_budgeting_and_preserves_the_exact_selected_snapshot():
    context = representative_context()
    context.scraped_profiles[0].data["unrelatedMedia"] = "PRIVATE_TRACKING" * 100000
    before = context.to_json()
    prepared = prepare_candidate_context(context)
    fake = provider()
    service = AIService(fake, assessment_max_input_tokens=assessment_estimate(prepared))
    assert asyncio.run(service.evaluate_candidate("Python", context)).score == 100
    assert context.to_json() == before
    assert fake.generate_structured.await_count == 2
    serialized = fake.generate_structured.await_args_list[1].kwargs["input_text"].split("CANDIDATE INFORMATION:\n", 1)[1]
    assert serialized == prepared.to_json()
    assert "PRIVATE_TRACKING" not in serialized


def test_output_budgets_are_independent_and_do_not_change_scoring():
    fake = provider()
    result = asyncio.run(AIService(
        fake, rubric_max_output_tokens=123, assessment_max_output_tokens=456,
    ).evaluate_candidate("Python", candidate()))
    assert result.score == result.assessment_coverage == 100
    first, second = [call.kwargs for call in fake.generate_structured.await_args_list]
    assert first["max_output_tokens"] == 123
    assert second["max_output_tokens"] == 456
    assert first["output_schema"] is EvaluationRubric
    assert second["output_schema"] is CandidateAssessment


def test_actual_sdk_schema_overhead_output_caps_and_usage_are_recorded_safely(monkeypatch, caplog):
    estimates = []

    async def handler(request):
        body = json.loads(request.content)
        stage = stage_for(request)
        assert body["truncation"] == "disabled"
        assert body["max_output_tokens"] == (123 if stage == "EvaluationRubric" else 456)
        envelope = {key: body[key] for key in ("instructions", "input", "text")}
        estimates.append(len(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 64)
        response = completed_response(request).json()
        response["usage"] = {
            "input_tokens": 17, "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 23, "output_tokens_details": {"reasoning_tokens": 5}, "total_tokens": 40,
        }
        return httpx2.Response(200, request=request, json=response, headers={"x-request-id": "req_usage"})

    async def run():
        async with client_for(handler) as client:
            state = workflow_for(client, monkeypatch)
            state.generation.return_value = AIService(
                state.generation.return_value._provider, rubric_max_output_tokens=123, assessment_max_output_tokens=456,
            )
            await state.workflow.evaluate_document(state.candidate.document_id, "PRIVATE_JOB")
            state.persist.assert_called_once()

    with caplog.at_level(logging.INFO, logger="ai"):
        asyncio.run(run())
    records = [record for record in caplog.records if record.name == "ai.adapters.openai"]
    assert len(records) == 2
    for record, estimate in zip(records, estimates):
        message = record.getMessage()
        assert f"estimated_input_tokens={estimate}" in message
        assert "provider_input_tokens=17" in message
        assert "provider_output_tokens=23" in message
        assert "provider_total_tokens=40" in message
        assert "request_id=req_usage" in message
    assert "PRIVATE_" not in caplog.text


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_completed_output_usage_at_the_cap_is_valid_but_an_excess_is_rejected(monkeypatch, delta):
    stages = []

    async def handler(request):
        stages.append(stage_for(request))
        body = completed_response(request).json()
        used = json.loads(request.content)["max_output_tokens"] + delta
        body["usage"] = {
            "input_tokens": 17, "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": used, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 17 + used,
        }
        return httpx2.Response(200, request=request, json=body)

    async def run():
        async with client_for(handler) as client:
            state = workflow_for(client, monkeypatch)
            if delta > 0:
                with pytest.raises(AIEvaluationStructuredOutputError):
                    await state.workflow.evaluate_document(state.candidate.document_id, "Python")
                state.persist.assert_not_called()
            else:
                await state.workflow.evaluate_document(state.candidate.document_id, "Python")
                state.persist.assert_called_once()

    asyncio.run(run())
    assert len(stages) == (1 if delta > 0 else 2)


@pytest.mark.parametrize("stage", ["EvaluationRubric", "CandidateAssessment"])
@pytest.mark.parametrize("kind, reason", [
    ("truncated_json", "output_token_limit"), ("incomplete_valid", "output_token_limit"),
    ("refusal", "refused"), ("mixed_refusal", "refused"),
    ("partial_message", "incomplete"), ("missing_output", "missing_output"),
    ("usage_exceeded", "output_token_limit"), ("malformed_output", "invalid_schema"),
])
def test_incomplete_refused_and_truncated_outputs_never_become_saved_results(monkeypatch, caplog, stage, kind, reason):
    requests = []

    async def handler(request):
        current = stage_for(request)
        requests.append(current)
        body = completed_response(request).json()
        if current == stage:
            limit = json.loads(request.content)["max_output_tokens"]
            body["usage"] = {
                "input_tokens": 17, "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": limit + (1 if kind == "usage_exceeded" else 0),
                "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 17 + limit,
            }
            if kind in {"truncated_json", "incomplete_valid"}:
                body["status"] = "incomplete"
                body["incomplete_details"] = {"reason": "max_output_tokens"}
                if kind == "truncated_json":
                    body["output"][0]["content"][0]["text"] = '{"PRIVATE_PARTIAL_JSON":'
            elif kind in {"refusal", "mixed_refusal"}:
                content = body["output"][0]["content"]
                if kind == "refusal":
                    content.clear()
                content.append({"type": "refusal", "refusal": "PRIVATE_REFUSAL"})
            elif kind == "partial_message":
                body["output"][0]["status"] = "in_progress"
            elif kind == "missing_output":
                body["output"] = []
            elif kind == "malformed_output":
                body["output"] = [123]
        return httpx2.Response(200, request=request, json=body, headers={"x-request-id": "req_partial"})

    async def run():
        async with client_for(handler, retries=1) as client:
            state = workflow_for(client, monkeypatch)
            with pytest.raises(AIEvaluationStructuredOutputError):
                await state.workflow.evaluate_document(state.candidate.document_id, "PRIVATE_JOB")
            state.persist.assert_not_called()

    with caplog.at_level(logging.INFO, logger="ai"):
        asyncio.run(run())
    assert requests == (["EvaluationRubric"] if stage == "EvaluationRubric" else ["EvaluationRubric", "CandidateAssessment"])
    record = [item for item in caplog.records if item.name == "ai.adapters.openai"][-1].getMessage()
    assert f"reason={reason}" in record
    assert "request_id=req_partial" in record
    assert "provider_input_tokens=17" in record
    assert re.search(r"provider_output_tokens=\d+", record)
    assert "PRIVATE_" not in caplog.text
