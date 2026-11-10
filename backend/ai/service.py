import json

from ai.provider import AIProvider
from ai.prompts import CANDIDATE_EVALUATION_INSTRUCTIONS, CV_ANALYSIS_INSTRUCTIONS
from ai.output_schemas import CVAnalysis
from ai.schemas import CandidateContext, CandidateEvaluation, ScoredCandidateEvaluation
from ai.scoring import score_evaluation


class AIService:
    """Generate structured CV analyses and job evaluations through an injected provider."""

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

    async def evaluate_candidate(
        self, job_description: str, candidate_context: CandidateContext,
    ) -> ScoredCandidateEvaluation:
        """Generate a rubric once, verify source references, and calculate its score."""
        if not isinstance(job_description, str) or not job_description.strip():
            raise ValueError("Job description cannot be empty")
        if not isinstance(candidate_context, CandidateContext):
            raise ValueError("A valid candidate context is required")
        context = CandidateContext.model_validate(candidate_context.model_dump())
        if not context.pdf_text.strip() and not any(
            profile.data for profile in context.scraped_profiles
        ):
            raise ValueError("Candidate context cannot be empty")

        # Validate provider objects before Pydantic's JSON mode can turn NaN into null.
        for profile in context.scraped_profiles:
            json.dumps(profile.data, allow_nan=False)
        context_json = context.to_json()
        evaluation = await self._provider.generate_structured(
            instructions=CANDIDATE_EVALUATION_INSTRUCTIONS,
            input_text=(
                f"JOB DESCRIPTION:\n{job_description.strip()}\n\n"
                f"CANDIDATE INFORMATION:\n{context_json}"
            ),
            output_schema=CandidateEvaluation,
        )
        result = score_evaluation(evaluation)
        profiles = {profile.link_id: profile for profile in context.scraped_profiles}
        for criterion in result.criteria:
            for evidence in criterion.evidence:
                if evidence.source == "pdf":
                    grounded = evidence.quote in context.pdf_text
                else:
                    profile = profiles.get(evidence.link_id) if evidence.link_id is not None else None
                    grounded = profile is not None and _contains_quote(profile.data, evidence.quote)
                if not grounded:
                    raise ValueError("Evaluation evidence does not match its candidate source")
        return result


def _contains_quote(value: object, quote: str) -> bool:
    """Check exact excerpts of profile string values or whole field names."""
    if isinstance(value, str):
        return quote in value
    if isinstance(value, dict):
        return any(quote == key or _contains_quote(item, quote) for key, item in value.items())
    if isinstance(value, list):
        return any(_contains_quote(item, quote) for item in value)
    return False
