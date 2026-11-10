import asyncio
from typing import TypeVar

import pytest
from pydantic import BaseModel

from ai.prompts.cv_analysis import CV_ANALYSIS_INSTRUCTIONS
from ai.providers.base import AIProvider
from ai.schemas.cv_analysis import CandidateIdentity, CVAnalysis
from ai.tasks.cv_analysis import CVAnalysisTask

OutputT = TypeVar("OutputT", bound=BaseModel)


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
    task = CVAnalysisTask(provider)

    result = asyncio.run(task.execute("John Smith\nSoftware Engineer"))

    assert result == expected
    assert isinstance(result, CVAnalysis)


def test_cv_analysis_passes_correct_arguments_to_provider():
    provider = FakeAIProvider(output=CVAnalysis(identity=CandidateIdentity(name="John Smith")))

    task = CVAnalysisTask(provider)

    asyncio.run(task.execute("   Sample CV  Text "))

    assert len(provider.calls) == 1
    assert provider.calls[0]["instructions"] == CV_ANALYSIS_INSTRUCTIONS
    assert provider.calls[0]["input_text"] == "Sample CV  Text"
    assert provider.calls[0]["output_schema"] is CVAnalysis


def test_cv_analysis_propagates_provider_failure():
    provider = FakeAIProvider()
    task = CVAnalysisTask(provider)

    with pytest.raises(RuntimeError, match="No test output configured"):
        asyncio.run(task.execute("Sample CV text"))


@pytest.mark.parametrize("text", ["", " ", "\n\t  "])
def test_cv_analysis_rejects_empty_text_before_provider_execution(text):
    provider = FakeAIProvider()

    with pytest.raises(ValueError, match="CV text cannot be empty"):
        asyncio.run(CVAnalysisTask(provider).execute(text))

    assert provider.calls == []
