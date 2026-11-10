from ai.provider import AIProvider
from ai.prompts import CV_ANALYSIS_INSTRUCTIONS
from ai.output_schemas import CVAnalysis


class AIService:
    """Generate structured CV analyses through an injected provider."""

    def __init__(self, provider: AIProvider) -> None:
        self._provider = provider

    async def analyze_cv(self, cv_text: str) -> CVAnalysis:
        """Reject blank text and analyze the surrounding-whitespace-stripped input."""
        if not cv_text or not cv_text.strip():
            raise ValueError("CV text cannot be empty")

        return await self._provider.generate_structured(
            instructions=CV_ANALYSIS_INSTRUCTIONS,
            input_text=cv_text.strip(),
            output_schema=CVAnalysis,
        )
