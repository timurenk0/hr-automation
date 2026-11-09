from ai.providers.base import AIProvider
from ai.schemas.cv_analysis import CVAnalysis
from ai.tasks.cv_analysis import CVAnalysisTask


class AIService:
    """Application service for coordinating AI-powered plugins"""

    def __init__(self, provider: AIProvider) -> None:
        self._provider = provider

    async def analyze_cv(self, cv_text: str) -> CVAnalysis:
        """Analyze extracted CV text"""
        task = CVAnalysisTask(self._provider)
        return await task.execute(cv_text)

    async def analyze_profiles(self, profile_data: str):
        """Analyze scraped professional profile data"""
        # To be implemented...

        raise NotImplementedError
