import asyncio

import pytest
from pydantic import BaseModel

from ai.prompts import CV_ANALYSIS_INSTRUCTIONS
from ai.provider import AIProvider, OutputT
from ai.output_schemas import CandidateIdentity, CVAnalysis
from ai.service import AIService


class FakeAIProvider(AIProvider):
    def __init__(self, output: BaseModel | None = None):
        self._output = output
        self.calls: list[dict[str, object]] = []

    async def generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT]
    ) -> OutputT:
        self.calls.append(
            {
                "instructions": instructions,
                "input_text": input_text,
                "output_schema": output_schema,
            }
        )

        if self._output is None:
            raise RuntimeError("No test output configured")

        return output_schema.model_validate(self._output)


def test_cv_analysis_returns_structured_output():
    expected = CVAnalysis(
        identity=CandidateIdentity(name="John Smith"), professional_summary="Software Engineer"
    )

    provider = FakeAIProvider(output=expected)
    service = AIService(provider)

    result = asyncio.run(service.analyze_cv("John Smith\nSoftware Engineer"))

    assert result == expected
    assert isinstance(result, CVAnalysis)


def test_cv_analysis_passes_correct_arguments_to_provider():
    provider = FakeAIProvider(output=CVAnalysis(identity=CandidateIdentity(name="John Smith")))

    service = AIService(provider)

    asyncio.run(service.analyze_cv("   Sample CV  Text "))

    assert len(provider.calls) == 1
    assert provider.calls[0]["instructions"] == CV_ANALYSIS_INSTRUCTIONS
    assert provider.calls[0]["input_text"] == "Sample CV  Text"
    assert provider.calls[0]["output_schema"] is CVAnalysis


def test_cv_analysis_propagates_provider_failure():
    provider = FakeAIProvider()
    service = AIService(provider)

    with pytest.raises(RuntimeError, match="No test output configured"):
        asyncio.run(service.analyze_cv("Sample CV text"))


@pytest.mark.parametrize("text", ["", " ", "\n\t  "])
def test_cv_analysis_rejects_empty_text_before_provider_execution(text):
    provider = FakeAIProvider()

    with pytest.raises(ValueError, match="CV text cannot be empty"):
        asyncio.run(AIService(provider).analyze_cv(text))

    assert provider.calls == []
