"""Explicit synthetic benchmark: python -m tests.benchmark_ai_concurrency.

Only fixed test fixtures and in-memory SDK transports are used. Results measure
local orchestration with simulated delay, never live-provider latency or quality.
"""

import asyncio
import json
import logging
from statistics import median
from time import monotonic
from unittest.mock import sentinel

import httpx2
from pytest import MonkeyPatch

from ai.adapters.openai import OpenAIProvider
from ai.context import prepare_candidate_context
from ai.exceptions import AIEvaluationTimeoutError
from ai.prompts import CANDIDATE_ASSESSMENT_INSTRUCTIONS, RUBRIC_GENERATION_INSTRUCTIONS
from ai.provider import AIInputBudgetError, AIProviderError, estimate_request_input_tokens
from ai.schemas import CandidateAssessment, CandidateContext, EvaluationRubric
from ai.service import AIService
from tests.test_ai_context_projection import representative_context
from tests.test_ai_reliability import client_for, completed_response, error_response, payload_for, stage_for, workflow_for


JOB = "Python backend developer; PostgreSQL preferred."
MOCK_DELAY_SECONDS = 0.01
SAMPLES = 3


def fixtures():
    raw = representative_context()
    return {
        "pdf_only": raw.model_copy(update={"scraped_profiles": []}, deep=True),
        "github": raw.model_copy(update={"scraped_profiles": raw.scraped_profiles[:2]}, deep=True),
        "linkedin": raw.model_copy(update={"scraped_profiles": raw.scraped_profiles[2:]}, deep=True),
        "combined": raw,
    }


def input_sizes(raw: CandidateContext):
    projected = prepare_candidate_context(raw)
    rubric = EvaluationRubric.model_validate(payload_for("EvaluationRubric"))

    def assessment_size(context: CandidateContext):
        return estimate_request_input_tokens(
            instructions=CANDIDATE_ASSESSMENT_INSTRUCTIONS,
            input_text=f"VALIDATED RUBRIC:\n{rubric.model_dump_json()}\n\nCANDIDATE INFORMATION:\n{context.to_json()}",
            output_schema=CandidateAssessment,
        )

    return {
        "raw_context_bytes": len(raw.to_json().encode("utf-8")),
        "projected_context_bytes": len(projected.to_json().encode("utf-8")),
        "rubric_estimated_input_tokens": estimate_request_input_tokens(
            instructions=RUBRIC_GENERATION_INSTRUCTIONS, input_text=f"JOB DESCRIPTION:\n{JOB}",
            output_schema=EvaluationRubric,
        ),
        "raw_assessment_estimated_input_tokens": assessment_size(raw),
        "assessment_estimated_input_tokens": assessment_size(projected),
    }


async def fixture_result(name, context):
    attempts = []

    async def handler(request):
        attempts.append(stage_for(request))
        await asyncio.sleep(MOCK_DELAY_SECONDS)
        return completed_response(request)

    durations = []
    async with client_for(handler) as client:
        service = AIService(OpenAIProvider(client, "test-model", limiter=asyncio.BoundedSemaphore(4)))
        await service.evaluate_candidate(JOB, context)  # Discard one warm-up.
        attempts.clear()
        for _ in range(SAMPLES):
            started = monotonic()
            result = await service.evaluate_candidate(JOB, context)
            assert result.score == 100
            durations.append((monotonic() - started) * 1000)
    assert len(attempts) == 2 * SAMPLES
    return {"fixture": name, **input_sizes(context), "logical_calls_per_evaluation": 2,
            "http_attempts_per_evaluation": 2, "median_service_ms": round(median(durations), 2)}


async def burst_result(limit):
    active = peak = attempts = 0

    async def handler(request):
        nonlocal active, peak, attempts
        active += 1
        attempts += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(MOCK_DELAY_SECONDS)
            return completed_response(request)
        finally:
            active -= 1

    limiter = asyncio.BoundedSemaphore(limit)
    context = fixtures()["combined"]
    async with client_for(handler) as client:
        services = [AIService(OpenAIProvider(client, "test-model", limiter=limiter)) for _ in range(6)]
        started = monotonic()
        results = await asyncio.gather(*[service.evaluate_candidate(JOB, context) for service in services])
        elapsed = (monotonic() - started) * 1000
    assert all(result.score == 100 for result in results)
    assert peak == limit and attempts == 12
    return {"limit": limit, "documents": 6, "http_attempts": attempts,
            "peak_in_flight": peak, "batch_ms": round(elapsed, 2)}


async def failure_result(kind):
    attempts = []

    async def handler(request):
        attempts.append((stage_for(request), request.headers.get("x-stainless-retry-count", "0")))
        await asyncio.sleep(MOCK_DELAY_SECONDS)
        if kind == "rate_limit":
            return error_response(request, 429)
        if kind == "truncated_assessment" and stage_for(request) == "CandidateAssessment":
            body = completed_response(request).json()
            body["status"] = "incomplete"
            body["incomplete_details"] = {"reason": "max_output_tokens"}
            body["output"][0]["content"][0]["text"] = '{"partial":'
            return httpx2.Response(200, request=request, json=body)
        return completed_response(request)

    limiter = asyncio.BoundedSemaphore(1)
    context = fixtures()["combined"]
    async with client_for(handler, retries=1) as client:
        service = AIService(
            OpenAIProvider(client, "test-model", limiter=limiter),
            rubric_max_input_tokens=1 if kind == "input_budget" else 32768,
        )
        started = monotonic()
        category = "succeeded"
        try:
            if kind in {"waiting_deadline", "cache_hit"}:
                await limiter.acquire()
                try:
                    with MonkeyPatch.context() as patch:
                        state = workflow_for(client, patch, deadline=0.02, limiter=limiter)
                        if kind == "cache_hit":
                            state.cache.return_value = sentinel.cached
                            state.generation.side_effect = AssertionError("Cache must not initialize providers")
                        await state.workflow.evaluate_document(state.candidate.document_id, JOB)
                finally:
                    limiter.release()
            else:
                await service.evaluate_candidate(JOB, context)
        except AIInputBudgetError:
            category = "input_budget"
        except AIProviderError as error:
            category = error.category
        except AIEvaluationTimeoutError:
            category = "timeout"
        elapsed = (monotonic() - started) * 1000
    return {"case": kind, "category": category, "http_attempts": len(attempts),
            "logical_calls_reaching_transport": sum(retry == "0" for _, retry in attempts),
            "elapsed_ms": round(elapsed, 2)}


async def benchmark():
    return {
        "measurement": "MOCKED: fixed responses, in-memory SDK transport, no live provider or PostgreSQL",
        "mock_delay_per_http_attempt_ms": MOCK_DELAY_SECONDS * 1000,
        "samples_per_fixture": SAMPLES,
        "token_estimate": "conservative UTF-8 envelope bytes + 64 framing units, not provider billing",
        "fixtures": [await fixture_result(name, context) for name, context in fixtures().items()],
        "bursts": [await burst_result(limit) for limit in (1, 2, 4)],
        "failures": [await failure_result(kind) for kind in (
            "input_budget", "truncated_assessment", "rate_limit", "waiting_deadline", "cache_hit",
        )],
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    print(json.dumps(asyncio.run(benchmark()), indent=2))
