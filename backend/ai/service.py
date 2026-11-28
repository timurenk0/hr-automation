import logging
from typing import Literal

from pydantic import ValidationError

from ai.context import prepare_candidate_context
from ai.provider import AIProvider
from ai.prompts import CANDIDATE_EVALUATION_INSTRUCTIONS
from ai.schemas import CandidateContext, CandidateEvaluation, ScoredCandidateEvaluation
from ai.scoring import EvaluationRubricError, score_evaluation


logger = logging.getLogger(__name__)

DevelopmentDiagnostic = Literal[
    "evaluation_provider_failed", "evaluation_provider_response_invalid",
    "evaluation_duplicate_criterion_id", "evaluation_invalid_weight_total",
    "evaluation_invalid_rubric", "evaluation_evidence_mismatch",
]


class AIService:
    """Generate job-specific candidate evaluations through an injected provider."""

    def __init__(self, provider: AIProvider, *, development_diagnostics: bool = False) -> None:
        self._provider = provider
        self._development_diagnostics = development_diagnostics

    def _diagnose(self, code: DevelopmentDiagnostic) -> None:
        # Development only: never add exception text, evidence, IDs, or provider
        # payloads here. Those values can contain credentials or candidate data.
        if self._development_diagnostics:
            logger.warning("AI development diagnostic: %s", code)

    async def evaluate_candidate(
        self, job_description: str, candidate_context: CandidateContext,
    ) -> ScoredCandidateEvaluation:
        """Generate a rubric once, verify source references, and calculate its score."""
        if not isinstance(job_description, str) or not job_description.strip():
            raise ValueError("Job description cannot be empty")
        if not isinstance(candidate_context, CandidateContext):
            raise ValueError("A valid candidate context is required")
        # Also project direct service inputs. The projection is idempotent, so
        # workflow snapshots and the actual model input remain identical.
        context = prepare_candidate_context(candidate_context)
        if not context.pdf_text.strip() and not any(
            profile.data for profile in context.scraped_profiles
        ):
            raise ValueError("Candidate context cannot be empty")

        context_json = context.to_json()
        # Development diagnostics identify the failing stage while preserving
        # the original exception and the workflow's public 502 error contract.
        try:
            evaluation = await self._provider.generate_structured(
                instructions=CANDIDATE_EVALUATION_INSTRUCTIONS,
                input_text=(
                    f"JOB DESCRIPTION:\n{job_description.strip()}\n\n"
                    f"CANDIDATE INFORMATION:\n{context_json}"
                ),
                output_schema=CandidateEvaluation,
            )
        except ValidationError:
            self._diagnose("evaluation_provider_response_invalid")
            raise
        except Exception:
            self._diagnose("evaluation_provider_failed")
            raise

        try:
            result = score_evaluation(evaluation)
        except EvaluationRubricError as error:
            self._diagnose(error.diagnostic_code)
            raise
        except ValidationError:
            self._diagnose("evaluation_invalid_rubric")
            raise
        profiles = {profile.link_id: profile for profile in context.scraped_profiles}
        for criterion in result.criteria:
            for evidence in criterion.evidence:
                if evidence.source == "pdf":
                    grounded = evidence.quote in context.pdf_text
                else:
                    profile = profiles.get(evidence.link_id) if evidence.link_id is not None else None
                    grounded = profile is not None and _contains_quote(profile.data, evidence.quote)
                if not grounded:
                    self._diagnose("evaluation_evidence_mismatch")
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
