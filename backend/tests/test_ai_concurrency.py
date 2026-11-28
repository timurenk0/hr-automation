import asyncio
import json
from unittest.mock import AsyncMock, Mock, sentinel
from uuid import uuid4

from fastapi import FastAPI, Request
import httpx2
from pydantic import SecretStr, ValidationError
import pytest

from ai.adapters.openai import OpenAIProvider
from ai.context import CandidateContextBuilder
from ai.dependencies import get_ai_generation_factory, get_ai_generation_limiter, get_ai_provider
from ai.exceptions import AIEvaluationTimeoutError
from ai.provider import AIProviderError
from ai.schemas import CandidateContext
from ai.service import AIService
from ai.workflow import DocumentAIWorkflow
from core.config import Settings
from tests.test_ai_reliability import client_for, completed_response, error_response, stage_for, workflow_for


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.delenv("AI_MAX_CONCURRENT_REQUESTS", raising=False)


async def assert_capacity(limiter, capacity):
    # Exercise the public API to detect both leaked and extra permits.
    for _ in range(capacity):
        await asyncio.wait_for(limiter.acquire(), timeout=1)
    assert limiter.locked()
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(limiter.acquire(), timeout=0.01)
    for _ in range(capacity):
        limiter.release()
    with pytest.raises(ValueError):
        limiter.release()


def service_for(client, limiter):
    return AIService(OpenAIProvider(client, "test-model", limiter=limiter))


def candidate():
    return CandidateContext(document_id=uuid4(), pdf_text="Python")


def test_concurrency_setting_defaults_and_environment_override(monkeypatch):
    assert Settings(database_url="sqlite://").ai_max_concurrent_requests == 4
    monkeypatch.setenv("AI_MAX_CONCURRENT_REQUESTS", "2")
    assert Settings(database_url="sqlite://").ai_max_concurrent_requests == 2


@pytest.mark.parametrize("value", [0, -1, True, None, 1.5, float("inf")])
def test_invalid_concurrency_limits_fail_configuration(value):
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite://", ai_max_concurrent_requests=value)


def test_dependencies_inject_one_limiter_without_acquiring_or_calling_sdk():
    async def run():
        app = FastAPI()
        limiter = asyncio.BoundedSemaphore(1)
        await limiter.acquire()
        client = Mock()
        app.state.openai_client, app.state.ai_generation_limiter = client, limiter
        request = Request({"type": "http", "app": app})
        settings = Settings(database_url="sqlite://")
        assert get_ai_generation_limiter(request) is limiter
        direct = get_ai_provider(client, settings, limiter)
        first = get_ai_generation_factory(request, settings)()
        second = get_ai_generation_factory(request, settings)()
        assert isinstance(direct, OpenAIProvider)
        assert isinstance(first._provider, OpenAIProvider)
        assert isinstance(second._provider, OpenAIProvider)
        assert direct._limiter is first._provider._limiter is second._provider._limiter is limiter
        assert limiter.locked()
        client.responses.with_raw_response.parse.assert_not_called()
        limiter.release()

    asyncio.run(run())


@pytest.mark.parametrize("limit", [1, 2, 4])
def test_both_stages_and_separate_provider_instances_share_the_limit(limit):
    async def run():
        limiter = asyncio.BoundedSemaphore(limit)
        active = peak = 0
        stages = []

        async def handler(request):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            stages.append(stage_for(request))
            try:
                await asyncio.sleep(0.01)
                return completed_response(request)
            finally:
                active -= 1

        async with client_for(handler) as client:
            services = [service_for(client, limiter) for _ in range(8)]
            results = await asyncio.gather(*[
                service.evaluate_candidate("Python", candidate()) for service in services
            ])
        assert peak == limit
        assert active == 0
        assert all(result.score == 100 for result in results)
        assert stages.count("EvaluationRubric") == stages.count("CandidateAssessment") == 8
        await assert_capacity(limiter, limit)

    asyncio.run(run())


@pytest.mark.parametrize("failure", ["provider", "structured_output", "semantic_validation"])
def test_failures_release_permits_and_later_generations_succeed(failure):
    async def run():
        limiter = asyncio.BoundedSemaphore(1)
        calls = 0

        async def handler(request):
            nonlocal calls
            calls += 1
            if calls == 1:
                if failure == "provider":
                    return error_response(request, 500)
                body = completed_response(request).json()
                if failure == "structured_output":
                    body["status"] = "incomplete"
                else:
                    payload = json.loads(body["output"][0]["content"][0]["text"])
                    payload["criteria"][0]["weight"] = 99
                    body["output"][0]["content"][0]["text"] = json.dumps(payload)
                return httpx2.Response(200, request=request, json=body)
            return completed_response(request)

        async with client_for(handler) as client:
            with pytest.raises(AIProviderError) as caught:
                await service_for(client, limiter).evaluate_candidate("Python", candidate())
            assert caught.value.category == failure
            assert (await service_for(client, limiter).evaluate_candidate("Python", candidate())).score == 100
        assert calls == 3
        await assert_capacity(limiter, 1)

    asyncio.run(run())


@pytest.mark.parametrize("cancel_waiter", [False, True])
def test_cancellation_of_waiting_or_running_generation_recovers_exact_capacity(cancel_waiter):
    async def run():
        limiter = asyncio.BoundedSemaphore(1)
        started, release = asyncio.Event(), asyncio.Event()
        calls = 0

        async def handler(request):
            nonlocal calls
            calls += 1
            if calls == 1:
                started.set()
                await release.wait()
            return completed_response(request)

        async with client_for(handler) as client:
            owner = asyncio.create_task(service_for(client, limiter).evaluate_candidate("Python", candidate()))
            await asyncio.wait_for(started.wait(), timeout=1)
            waiter = asyncio.create_task(service_for(client, limiter).evaluate_candidate("Python", candidate()))
            await asyncio.sleep(0.01)
            assert calls == 1 and limiter.locked()
            cancelled = waiter if cancel_waiter else owner
            cancelled.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled
            if cancel_waiter:
                assert limiter.locked()  # Cancelling a waiter cannot release the owner's permit.
                release.set()
                assert (await asyncio.wait_for(owner, timeout=1)).score == 100
            else:
                assert (await asyncio.wait_for(waiter, timeout=1)).score == 100
            assert (await service_for(client, limiter).evaluate_candidate("Python", candidate())).score == 100
        await assert_capacity(limiter, 1)

    asyncio.run(run())


def test_deadline_expires_while_waiting_without_an_sdk_call_or_partial_write(monkeypatch):
    async def run():
        limiter = asyncio.BoundedSemaphore(1)
        await limiter.acquire()
        handler = AsyncMock(side_effect=AssertionError("Waiting must not call the SDK transport"))
        async with client_for(handler) as client:
            state = workflow_for(client, monkeypatch, deadline=0.02, limiter=limiter)
            with pytest.raises(AIEvaluationTimeoutError):
                await state.workflow.evaluate_document(state.candidate.document_id, "Python")
            handler.assert_not_awaited()
            state.persist.assert_not_called()
            state.sessions.assert_not_called()
            assert limiter.locked()
            limiter.release()
            state.workflow._generation_deadline_seconds = 1
            handler.side_effect = completed_response
            assert await state.workflow.evaluate_document(state.candidate.document_id, "Python") is sentinel.saved
        await assert_capacity(limiter, 1)

    asyncio.run(run())


def test_permit_is_held_through_sdk_retry_backoff():
    async def run():
        limiter = asyncio.BoundedSemaphore(1)
        first_attempt = asyncio.Event()
        requests = []

        async def handler(request):
            text = json.loads(request.content)["input"]
            requests.append(text)
            if len(requests) == 1:
                first_attempt.set()
                return error_response(request, 500, retry_after="0.05")
            return completed_response(request)

        async with client_for(handler, retries=1) as client:
            first = asyncio.create_task(service_for(client, limiter).evaluate_candidate("FIRST Python", candidate()))
            await first_attempt.wait()
            second = asyncio.create_task(service_for(client, limiter).evaluate_candidate("SECOND Python", candidate()))
            results = await asyncio.gather(first, second)
        assert all(result.score == 100 for result in results)
        assert len(requests) == 5
        assert requests[0] == requests[1] == "JOB DESCRIPTION:\nFIRST Python"
        await assert_capacity(limiter, 1)

    asyncio.run(run())


def test_output_parsing_and_scoring_do_not_hold_a_permit(monkeypatch):
    from ai.scoring import score_evaluation

    async def run():
        limiter = asyncio.BoundedSemaphore(1)

        def score(value):
            assert not limiter.locked()
            return score_evaluation(value)

        monkeypatch.setattr("ai.service.score_evaluation", score)
        async with client_for(completed_response) as client:
            original_request = client.responses.with_raw_response.parse

            async def raw_request(**kwargs):
                raw = await original_request(**kwargs)
                original_parse = raw.parse

                def parse():
                    assert not limiter.locked()
                    return original_parse()

                monkeypatch.setattr(raw, "parse", parse)
                return raw

            monkeypatch.setattr(client.responses.with_raw_response, "parse", raw_request)
            assert (await service_for(client, limiter).evaluate_candidate("Python", candidate())).score == 100
        await assert_capacity(limiter, 1)

    asyncio.run(run())


@pytest.mark.parametrize("configured", [False, True])
def test_cache_hit_needs_neither_provider_initialization_nor_a_permit(monkeypatch, configured):
    async def run():
        limiter = asyncio.BoundedSemaphore(1)
        await limiter.acquire()
        app = FastAPI()
        app.state.openai_client = Mock() if configured else None
        app.state.ai_generation_limiter = limiter if configured else None
        settings = Settings(database_url="sqlite://", openai_api_key=SecretStr("test-key") if configured else None)
        generation = get_ai_generation_factory(Request({"type": "http", "app": app}), settings)
        provider_factory = Mock(side_effect=AssertionError("Cache hit must not initialize a provider"))
        monkeypatch.setattr("ai.dependencies.get_ai_provider", provider_factory)
        sessions = Mock(side_effect=AssertionError("No database in this unit test"))
        context = candidate()
        builder = Mock(spec=CandidateContextBuilder)
        builder.build_async = AsyncMock(return_value=context)
        workflow = DocumentAIWorkflow(sessions, generation, model_name="test-model", context_builder=builder, generation_deadline_seconds=0.001)
        monkeypatch.setattr(workflow, "_read_evaluation_cache", Mock(return_value=sentinel.cached))
        monkeypatch.setattr(workflow, "_persist_evaluation", Mock(side_effect=AssertionError("Cache hits must not write")))
        assert await workflow.evaluate_document(context.document_id, "Python") is sentinel.cached
        assert limiter.locked()
        provider_factory.assert_not_called()
        sessions.assert_not_called()
        limiter.release()

    asyncio.run(run())
