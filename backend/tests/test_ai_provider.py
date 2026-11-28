import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from openai import AsyncOpenAI
from openai.types.responses import Response
import pytest

from ai.adapters.openai import OpenAIProvider
from ai.provider import AIProviderError
from ai.schemas import CandidateEvaluation
from tests.test_evaluation_repository import evaluation


def test_provider_passes_configured_model_and_schema_and_returns_parsed_output(evaluation):
    expected = CandidateEvaluation.model_validate(evaluation.model_dump(exclude={"score", "assessment_coverage"}))
    client = Mock(spec=AsyncOpenAI)
    client.responses = SimpleNamespace(parse=AsyncMock(
        return_value=SimpleNamespace(output_parsed=expected, status="completed"),
    ))
    provider = OpenAIProvider(client, "configured-model")

    result = asyncio.run(provider.generate_structured(
        instructions="Evaluate job qualifications", input_text="Python developer", output_schema=CandidateEvaluation,
    ))

    assert result is expected
    client.responses.parse.assert_awaited_once_with(
        model="configured-model", instructions="Evaluate job qualifications", input="Python developer",
        text_format=CandidateEvaluation,
    )


@pytest.mark.parametrize("kind", ["success", "refusal", "incomplete", "invalid_schema"])
def test_sdk_structured_outputs_are_parsed_without_network(monkeypatch, kind, evaluation):
    payload = evaluation.model_dump(mode="json", exclude={"score", "assessment_coverage"})
    if kind == "invalid_schema":
        payload["criteria"][0]["unexpected"] = True
    content = {"type": "output_text", "text": json.dumps(payload), "annotations": []}
    if kind == "refusal":
        content = {"type": "refusal", "refusal": "Cannot analyze this document"}
    raw_response = Response.model_validate({
        "id": "resp_test", "object": "response", "created_at": 0,
        "model": "configured-model", "status": "incomplete" if kind == "incomplete" else "completed",
        "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
        "output": [] if kind == "incomplete" else [{
            "id": "msg_test", "type": "message", "role": "assistant",
            "status": "completed", "content": [content],
        }],
    })

    # Replace the HTTP boundary while retaining SDK schema generation and parsing.
    async def post(path, *, body, options, **kwargs):
        assert path == "/responses"
        assert body["model"] == "configured-model"
        assert body["input"] == "Alice, Python developer"
        assert body["instructions"] == "Evaluate job qualifications"
        schema = body["text"]["format"]
        assert schema["type"] == "json_schema"
        assert schema["strict"] is True
        assert schema["name"] == "CandidateEvaluation"
        assert schema["schema"]["additionalProperties"] is False
        return options["post_parser"](raw_response)

    async def run():
        async with AsyncOpenAI(api_key="test-only-key", max_retries=0) as client:
            request = AsyncMock(side_effect=post)
            monkeypatch.setattr(client.responses, "_post", request)
            provider = OpenAIProvider(client, "configured-model")
            result = await provider.generate_structured(
                instructions="Evaluate job qualifications", input_text="Alice, Python developer",
                output_schema=CandidateEvaluation,
            )
            request.assert_awaited_once()
            return result

    if kind != "success":
        with pytest.raises(AIProviderError) as caught:
            asyncio.run(run())
        assert caught.value.category == "structured_output"
    else:
        result = asyncio.run(run())
        assert isinstance(result, CandidateEvaluation)
        assert result.model_dump() == CandidateEvaluation.model_validate(payload).model_dump()
        assert result.criteria[0].evidence[0].quote == "Python"


def test_provider_normalizes_sdk_errors_without_adding_retries():
    failure = RuntimeError("Mock SDK failure")
    client = Mock(spec=AsyncOpenAI)
    client.responses = SimpleNamespace(parse=AsyncMock(side_effect=failure))

    with pytest.raises(AIProviderError) as caught:
        asyncio.run(OpenAIProvider(client, "configured-model").generate_structured(
            instructions="Evaluate", input_text="Alice", output_schema=CandidateEvaluation,
        ))

    assert caught.value.category == "provider"
    assert caught.value.__cause__ is failure
    client.responses.parse.assert_awaited_once()
