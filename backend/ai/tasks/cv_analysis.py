from ai.providers.base import AIProvider
from ai.prompts.cv_analysis import CV_ANALYSIS_INSTRUCTIONS
from ai.schemas.cv_analysis import CVAnalysis


class CVAnalysisTask:
    """Orchestrates structured CV analysis using an AI provider"""

    def __init__(self, provider: AIProvider) -> None:
        self._provider = provider

    async def execute(self, cv_text: str) -> CVAnalysis:
        """Analyze extracted CV text and return structured information"""

        if not cv_text or not cv_text.strip():
            raise ValueError("CV text cannot be empty")

        return await self._provider.generate_structured(
            instructions=CV_ANALYSIS_INSTRUCTIONS,
            input_text=cv_text.strip(),
            output_schema=CVAnalysis,
        )
