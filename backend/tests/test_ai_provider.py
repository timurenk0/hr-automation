import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from openai import AsyncOpenAI
from openai.types.responses import Response
from pydantic import ValidationError
import pytest

from ai.providers.openai import OpenAIProvider
from ai.schemas.cv_analysis import CandidateIdentity, CVAnalysis


def test_provider_passes_configured_model_and_schema_and_returns_parsed_output():
    expected = CVAnalysis(identity=CandidateIdentity(name="Alice"))
    client = Mock(spec=AsyncOpenAI)
    client.responses = SimpleNamespace(parse=AsyncMock(
        return_value=SimpleNamespace(output_parsed=expected),
    ))
    provider = OpenAIProvider(client, "configured-model")

    result = asyncio.run(provider.generate_structured(
        instructions="Extract CV facts", input_text="Alice", output_schema=CVAnalysis,
    ))

    assert result is expected
    client.responses.parse.assert_awaited_once_with(
        model="configured-model", instructions="Extract CV facts", input="Alice",
        text_format=CVAnalysis,
    )


@pytest.mark.parametrize("kind", ["success", "refusal", "incomplete", "invalid_schema"])
def test_sdk_structured_outputs_are_parsed_without_network(monkeypatch, kind):
    payload = {"identity": {"name": "Alice"}, "skills": [
        {"name": "Python", "evidence": [{"quote": "Python developer"}]},
    ]}
    if kind == "invalid_schema":
        payload["skills"] = [{"name": "Python", "unexpected": True}]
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
        assert body["instructions"] == "Extract CV facts"
        schema = body["text"]["format"]
        assert schema["type"] == "json_schema"
        assert schema["strict"] is True
        assert schema["name"] == "CVAnalysis"
        assert schema["schema"]["additionalProperties"] is False
        return options["post_parser"](raw_response)

    async def run():
        async with AsyncOpenAI(api_key="test-only-key", max_retries=0) as client:
            request = AsyncMock(side_effect=post)
            monkeypatch.setattr(client.responses, "_post", request)
            provider = OpenAIProvider(client, "configured-model")
            result = await provider.generate_structured(
                instructions="Extract CV facts", input_text="Alice, Python developer",
                output_schema=CVAnalysis,
            )
            request.assert_awaited_once()
            return result

    if kind == "invalid_schema":
        with pytest.raises(ValidationError):
            asyncio.run(run())
    elif kind in {"refusal", "incomplete"}:
        with pytest.raises(RuntimeError, match="no structured output"):
            asyncio.run(run())
    else:
        result = asyncio.run(run())
        assert isinstance(result, CVAnalysis)
        assert result.model_dump() == CVAnalysis.model_validate(payload).model_dump()
        assert result.skills[0].evidence[0].quote == "Python developer"


def test_provider_propagates_sdk_errors_without_retrying():
    failure = RuntimeError("Mock SDK failure")
    client = Mock(spec=AsyncOpenAI)
    client.responses = SimpleNamespace(parse=AsyncMock(side_effect=failure))

    with pytest.raises(RuntimeError) as caught:
        asyncio.run(OpenAIProvider(client, "configured-model").generate_structured(
            instructions="Extract", input_text="Alice", output_schema=CVAnalysis,
        ))

    assert caught.value is failure
    client.responses.parse.assert_awaited_once()
