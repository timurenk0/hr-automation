import logging
from typing import Literal

from pydantic import ValidationError

from ai.context import prepare_candidate_context
from ai.provider import AIProvider, AIProviderError, OutputT
from ai.prompts import CANDIDATE_ASSESSMENT_INSTRUCTIONS, RUBRIC_GENERATION_INSTRUCTIONS
from ai.schemas import CandidateAssessment, CandidateContext, EvaluationRubric, ScoredCandidateEvaluation
from ai.scoring import EvaluationRubricError, compose_evaluation, score_evaluation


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

    async def _generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT],
    ) -> OutputT:
        """Keep provider error propagation and safe diagnostics identical in both stages."""
        try:
            return await self._provider.generate_structured(
                instructions=instructions, input_text=input_text, output_schema=output_schema,
            )
        except AIProviderError as error:
            if error.category == "structured_output":
                self._diagnose("evaluation_provider_response_invalid")
            elif error.category == "semantic_validation" and isinstance(error.__cause__, ValidationError):
                self._diagnose_rubric_validation(error.__cause__)
            else:
                self._diagnose("evaluation_provider_failed")
            raise
        except ValidationError:
            self._diagnose("evaluation_provider_response_invalid")
            raise
        except Exception:
            self._diagnose("evaluation_provider_failed")
            raise

    def _diagnose_rubric_validation(self, error: ValidationError) -> None:
        # Pydantic wraps the shared rubric error. Inspect only its controlled code,
        # never log validation input or exception messages containing source text.
        for detail in error.errors(include_input=False):
            cause = detail.get("ctx", {}).get("error")
            if isinstance(cause, EvaluationRubricError):
                self._diagnose(cause.diagnostic_code)
                return
        self._diagnose("evaluation_invalid_rubric")

    async def evaluate_candidate(
        self, job_description: str, candidate_context: CandidateContext,
    ) -> ScoredCandidateEvaluation:
        """Generate job criteria, assess the candidate, verify evidence, and score."""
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
        # The job-only request cannot tailor criteria or weights to this candidate.
        rubric_output = await self._generate_structured(
            instructions=RUBRIC_GENERATION_INSTRUCTIONS,
            input_text=f"JOB DESCRIPTION:\n{job_description.strip()}",
            output_schema=EvaluationRubric,
        )
        try:
            # Revalidate even if a provider returned a constructed or mutated model.
            rubric = EvaluationRubric.model_validate(
                rubric_output.model_dump(warnings=False)
                if isinstance(rubric_output, EvaluationRubric) else rubric_output,
            )
        except ValidationError as error:
            self._diagnose_rubric_validation(error)
            raise

        # Only validated definitions cross the stage boundary. Assessment output
        # cannot contain replacement definitions/weights and must cover every ID.
        assessment_output = await self._generate_structured(
            instructions=CANDIDATE_ASSESSMENT_INSTRUCTIONS,
            input_text=(
                f"VALIDATED RUBRIC:\n{rubric.model_dump_json()}\n\n"
                f"CANDIDATE INFORMATION:\n{context_json}"
            ),
            output_schema=CandidateAssessment,
        )
        try:
            assessment = CandidateAssessment.model_validate(
                assessment_output.model_dump(warnings=False)
                if isinstance(assessment_output, CandidateAssessment) else assessment_output,
            )
            result = score_evaluation(compose_evaluation(rubric, assessment))
        except EvaluationRubricError as error:
            self._diagnose(error.diagnostic_code)
            raise
        except ValueError:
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
