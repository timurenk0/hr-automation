import asyncio
from typing import TypeVar

import pytest
from pydantic import BaseModel

from ai.prompts.cv_analysis import CV_ANALYSIS_INSTRUCTIONS
from ai.providers.base import AIProvider
from ai.schemas.cv_analysis import CVAnalysis
from ai.tasks.cv_analysis import CVAnalysisTask

OutputT = TypeVar("OutputT", bound=BaseModel)


class TestAIProvider(AIProvider):
    def __init__(self, output: BaseModel | None = None):
        self._output = output
        self._calls = []

    async def generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT]
    ) -> OutputT:
        self._calls.append(
            {
                "instructions": instructions,
                "input_text": input_text,
                "output_schema": output_schema,
            }
        )

        if self._output is None:
            raise RuntimeError("No test output configured")

        return self._output


def text_cv_analysis_returns_structured_output():
    expected = CVAnalysis(
        identity={"name": "John Smith"}, professional_summary="Software Engineer"
    )

    provider = TestAIProvider(output=expected)
    task = CVAnalysisTask(provider)

    result = asyncio.run(task.execute("John Smith\nSoftware Engineer"))

    assert result == expected
    assert isinstance(result, CVAnalysis)


def test_cv_analysis_passes_correct_arguments_to_provider():
    provider = TestAIProvider(output=CVAnalysis(identity={"name": "John Smith"}))

    task = CVAnalysisTask(provider)

    asyncio.run(task.exectute("   Sample CV  Text "))

    assert len(provider._calls) == 1
    assert provider.calls[0]["instructions"] == CV_ANALYSIS_INSTRUCTIONS
    assert provider.calls[0]["input_text"] == "Sample CV Text"
    assert provider.calls[0]["output_schema"] is CVAnalysisTask


def test_cv_analysis_rejects_empty_lines():
    provider = TestAIProvider()
    task = CVAnalysisTask(provider)

    with pytest.raises(RuntimeError, match="No test output configured"):
        asyncio.run(task.execute("Sample CV text"))
