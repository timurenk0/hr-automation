"""Validate generated rubrics and calculate scores without model arithmetic."""

import math

from ai.schemas import (
    CandidateAssessment, CandidateEvaluation, EvaluationCriterion, EvaluationRubric,
    ScoredCandidateEvaluation, validate_rubric_criteria,
)
# Preserve existing imports used by service diagnostics and scoring consumers.
from ai.schemas import EvaluationRubricError as EvaluationRubricError
from ai.schemas import WEIGHT_SUM_TOLERANCE as WEIGHT_SUM_TOLERANCE


def compose_evaluation(
    rubric: EvaluationRubric, assessment: CandidateAssessment,
) -> CandidateEvaluation:
    """Join validated stages by ID in rubric order, without generating or scoring."""
    # Revalidate mutated/model_construct outputs just as score_evaluation does.
    rubric = EvaluationRubric.model_validate(rubric.model_dump(warnings=False))
    assessment = CandidateAssessment.model_validate(assessment.model_dump(warnings=False))
    definitions = {criterion.criterion_id for criterion in rubric.criteria}
    assessments = {item.criterion_id: item for item in assessment.assessments}
    if assessments.keys() - definitions:
        raise ValueError("Assessment references unknown criterion IDs")
    if definitions - assessments.keys():
        raise ValueError("Assessment is missing rubric criterion IDs")

    criteria = [EvaluationCriterion(
        **criterion.model_dump(),
        **assessments[criterion.criterion_id].model_dump(exclude={"criterion_id"}),
    ) for criterion in rubric.criteria]
    return CandidateEvaluation(criteria=criteria, summary=assessment.summary)


def score_evaluation(evaluation: CandidateEvaluation) -> ScoredCandidateEvaluation:
    """Require a complete rubric; unknown assessments suppress the overall score."""
    # Validate again even if a provider returned a mutated or constructed model.
    # The generated contract excludes score fields, so they cannot override Python.
    payload = (
        evaluation.model_dump(warnings=False)
        if isinstance(evaluation, CandidateEvaluation) else evaluation
    )
    validated = CandidateEvaluation.model_validate(payload)
    total_weight = validate_rubric_criteria(validated.criteria)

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
