from copy import deepcopy

import pytest
from pydantic import ValidationError

from ai.schemas import (
    CandidateEvaluation, EvaluationCriterion, ScoredCandidateEvaluation,
)
from ai.scoring import score_evaluation


def rubric(*assessments):
    return {
        "criteria": [{
            "criterion_id": f"criterion_{index}", "name": "Python", "description": "Use Python",
            "weight": weight, "required": True, "status": status,
            "evidence": [] if status == "unknown" else [
                {"source": "pdf", "link_id": None, "quote": "Python"},
            ],
            "explanation": "Source establishes the assessment." if status != "unknown" else "No evidence.",
        } for index, (status, weight) in enumerate(assessments)],
        "summary": "Evidence-based assessment.",
    }


@pytest.mark.parametrize("assessments, score, coverage", [
    ([("met", 100)], 100, 100),
    ([("partial", 100)], 50, 100),
    ([("not_met", 100)], 0, 100),
    ([("unknown", 100)], None, 0),
    ([("met", 50), ("partial", 30), ("not_met", 20)], 65, 100),
    ([("met", 60), ("unknown", 40)], None, 60),
    ([("not_met", 25), ("unknown", 75)], None, 25),
    ([("met", 100), ("unknown", 0)], None, 100),
    ([("partial", 0), ("met", 100)], 100, 100),
])
def test_fixed_multipliers_and_weighted_coverage(assessments, score, coverage):
    evaluation = CandidateEvaluation.model_validate(rubric(*assessments))
    before = deepcopy(evaluation.model_dump())

    result = score_evaluation(evaluation)

    assert isinstance(result, ScoredCandidateEvaluation)
    assert isinstance(result, CandidateEvaluation)
    assert result.score == score
    assert result.assessment_coverage == coverage
    assert result.criteria == evaluation.criteria
    assert evaluation.model_dump() == before
    assert score_evaluation(evaluation) == result
    assert ScoredCandidateEvaluation.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize("weights", [[0], [99], [101], [25, 25], [60, 60]])
def test_weights_must_total_100(weights):
    # Constructing bypasses Pydantic, as a broken provider implementation might do.
    criteria = [EvaluationCriterion.model_construct(**criterion) for criterion in
                rubric(*[("unknown", weight) for weight in weights])["criteria"]]
    invalid = CandidateEvaluation.model_construct(criteria=criteria, summary="Summary")
    with pytest.raises(ValueError):
        score_evaluation(invalid)


@pytest.mark.parametrize("weight", [-1, 101, float("nan"), float("inf"), -float("inf"), True, "100"])
def test_invalid_weights_rejected_by_schema_and_scoring(weight):
    payload = rubric(("unknown", weight))
    with pytest.raises(ValidationError):
        CandidateEvaluation.model_validate(payload)
    invalid = CandidateEvaluation.model_construct(
        criteria=[EvaluationCriterion.model_construct(**payload["criteria"][0])], summary="Summary",
    )
    with pytest.raises(ValidationError):
        score_evaluation(invalid)


@pytest.mark.parametrize("weight", [99.9999995, 100.0000000])
def test_small_weight_sum_rounding_tolerance_is_normalized(weight):
    result = score_evaluation(CandidateEvaluation.model_validate(rubric(("met", weight))))
    assert result.score == 100
    assert result.assessment_coverage == 100


def test_weight_outside_tolerance_is_rejected():
    with pytest.raises(ValueError, match="total 100"):
        score_evaluation(CandidateEvaluation.model_validate(rubric(("met", 99.99999))))


def test_duplicate_ids_including_surrounding_whitespace_are_rejected():
    payload = rubric(("met", 50), ("partial", 50))
    payload["criteria"][1]["criterion_id"] = " criterion_0 "
    with pytest.raises(ValueError, match="unique"):
        score_evaluation(CandidateEvaluation.model_validate(payload))


@pytest.mark.parametrize("field", ["criterion_id", "name", "description", "explanation"])
@pytest.mark.parametrize("value", [None, "", " \n "])
def test_criterion_text_cannot_be_missing_or_blank(field, value):
    payload = rubric(("unknown", 100))
    payload["criteria"][0][field] = value
    with pytest.raises(ValidationError):
        CandidateEvaluation.model_validate(payload)


def test_missing_id_and_empty_criteria_are_rejected():
    payload = rubric(("unknown", 100))
    del payload["criteria"][0]["criterion_id"]
    with pytest.raises(ValidationError):
        CandidateEvaluation.model_validate(payload)
    with pytest.raises(ValidationError):
        CandidateEvaluation(criteria=[], summary="Summary")


@pytest.mark.parametrize("status", ["succeeded", "MET", "unsure", None])
def test_invalid_status_is_rejected_even_for_unvalidated_provider_models(status):
    invalid = CandidateEvaluation.model_construct(
        criteria=[EvaluationCriterion.model_construct(**rubric((status, 100))["criteria"][0])],
        summary="Summary",
    )
    with pytest.raises(ValidationError):
        score_evaluation(invalid)


@pytest.mark.parametrize("status", ["met", "partial", "not_met"])
def test_missing_evidence_cannot_be_a_known_assessment(status):
    payload = rubric((status, 100))
    payload["criteria"][0]["evidence"] = []
    with pytest.raises(ValidationError, match="supporting evidence"):
        CandidateEvaluation.model_validate(payload)


@pytest.mark.parametrize("field", ["score", "assessment_coverage", "formula", "multipliers"])
def test_provider_cannot_supply_scoring_fields(field):
    payload = rubric(("unknown", 100))
    payload[field] = 100
    with pytest.raises(ValidationError, match="Extra inputs"):
        CandidateEvaluation.model_validate(payload)


def test_required_flag_does_not_change_the_fixed_scoring_formula():
    payload = rubric(("partial", 100))
    required = score_evaluation(CandidateEvaluation.model_validate(payload))
    payload["criteria"][0]["required"] = False
    preferred = score_evaluation(CandidateEvaluation.model_validate(payload))
    assert required.score == preferred.score == 50
