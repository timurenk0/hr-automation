"""Validate generated rubrics and calculate scores without model arithmetic."""

import math
from typing import Literal

from ai.schemas import CandidateEvaluation, ScoredCandidateEvaluation


WEIGHT_SUM_TOLERANCE = 1e-6


class EvaluationRubricError(ValueError):
    """Keep a controlled diagnostic reason separate from the rejected model output."""

    diagnostic_code: Literal["evaluation_duplicate_criterion_id", "evaluation_invalid_weight_total"]

    def __init__(
        self, message: str, *,
        diagnostic_code: Literal["evaluation_duplicate_criterion_id", "evaluation_invalid_weight_total"],
    ):
        super().__init__(message)
        self.diagnostic_code = diagnostic_code


def score_evaluation(evaluation: CandidateEvaluation) -> ScoredCandidateEvaluation:
    """Require a complete rubric; unknown assessments suppress the overall score."""
    # Validate again even if a provider returned a mutated or constructed model.
    # The generated contract excludes score fields, so they cannot override Python.
    payload = (
        evaluation.model_dump(warnings=False)
        if isinstance(evaluation, CandidateEvaluation) else evaluation
    )
    validated = CandidateEvaluation.model_validate(payload)
    identifiers = [criterion.criterion_id for criterion in validated.criteria]
    if len(identifiers) != len(set(identifiers)):
        raise EvaluationRubricError(
            "Criterion IDs must be unique", diagnostic_code="evaluation_duplicate_criterion_id",
        )

    total_weight = math.fsum(criterion.weight for criterion in validated.criteria)
    if not math.isclose(total_weight, 100.0, rel_tol=0, abs_tol=WEIGHT_SUM_TOLERANCE):
        raise EvaluationRubricError(
            "Criterion weights must total 100", diagnostic_code="evaluation_invalid_weight_total",
        )

    # Only these fixed multipliers participate in scoring. Unknown is excluded
    # from coverage and suppresses the score even when its weight is zero.
    multipliers = {"met": 1.0, "partial": 0.5, "not_met": 0.0, "unknown": None}
    assessed_weight = math.fsum(
        criterion.weight for criterion in validated.criteria if criterion.status != "unknown"
    )
    has_unknown = any(criterion.status == "unknown" for criterion in validated.criteria)
    weighted_scores = []
    for criterion in validated.criteria:
        multiplier = multipliers[criterion.status]
        if multiplier is not None:
            weighted_scores.append(criterion.weight * multiplier)

    # Normalize only the accepted floating-point sum tolerance to the 0–100 scale.
    return ScoredCandidateEvaluation(
        **validated.model_dump(),
        score=None if has_unknown else math.fsum(weighted_scores) * 100 / total_weight,
        assessment_coverage=assessed_weight * 100 / total_weight,
    )
