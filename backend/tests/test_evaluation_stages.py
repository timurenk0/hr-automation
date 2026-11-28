import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

from openai import AsyncOpenAI
from openai.types.responses import Response
from pydantic import ValidationError
import pytest

from ai.adapters.openai import OpenAIProvider
from ai.provider import AIProviderError
from ai.schemas import (
    CandidateAssessment, CandidateEvaluation, CriterionAssessment, EvaluationRubric,
    RubricCriterion, ScoredCandidateEvaluation,
)
from ai.scoring import EvaluationRubricError, WEIGHT_SUM_TOLERANCE, compose_evaluation, score_evaluation


def rubric_payload(weights=(60, 40)):
    return {"criteria": [{
        "criterion_id": identifier, "name": name, "description": f"Experience using {name}",
        "weight": weight, "required": required,
    } for identifier, name, weight, required in zip(
        ["python", "postgres"], ["Python", "PostgreSQL"], weights, [True, False],
    )]}


def assessment_payload(statuses=("met", "partial")):
    return {"assessments": [{
        "criterion_id": identifier, "status": status,
        "evidence": [] if status == "unknown" else [{
            "source": "pdf", "link_id": None, "quote": f"  {quote}  ",
        }], "explanation": "Evidence-based assessment." if status != "unknown" else "Evidence unavailable.",
    } for identifier, quote, status in zip(
        ["python", "postgres"], ["Python", "PostgreSQL"], statuses,
    )], "summary": "  Assessment of the supplied candidate.\n"}


def test_stage_contracts_separate_definitions_and_assessments():
    rubric = EvaluationRubric.model_validate(rubric_payload())
    assessment = CandidateAssessment.model_validate(assessment_payload())
    assert type(rubric.criteria[0]) is RubricCriterion
    assert type(assessment.assessments[0]) is CriterionAssessment
    assert set(rubric.model_dump()) == {"criteria"}
    assert set(rubric.criteria[0].model_dump()) == {
        "criterion_id", "name", "description", "weight", "required",
    }
    assert set(assessment.model_dump()) == {"assessments", "summary"}
    assert set(assessment.assessments[0].model_dump()) == {
        "criterion_id", "status", "evidence", "explanation",
    }
    assert rubric.criteria[0].required is True
    assert rubric.criteria[1].required is False
    assert rubric.criteria[0].weight == 60.0
    assert assessment.summary == "Assessment of the supplied candidate."
    assert assessment.assessments[0].evidence[0].quote == "  Python  "
    assert EvaluationRubric.model_validate_json(rubric.model_dump_json()) == rubric
    assert CandidateAssessment.model_validate_json(assessment.model_dump_json()) == assessment


@pytest.mark.parametrize("field", ["criterion_id", "name", "description"])
@pytest.mark.parametrize("value", [None, "", " \n "])
def test_rubric_reuses_required_text_validation(field, value):
    payload = rubric_payload()
    payload["criteria"][0][field] = value
    with pytest.raises(ValidationError):
        EvaluationRubric.model_validate(payload)


@pytest.mark.parametrize("weight", [-1, 101, float("nan"), float("inf"), -float("inf"), True, "60"])
def test_rubric_reuses_finite_bounded_strict_weight_validation(weight):
    payload = rubric_payload()
    payload["criteria"][0]["weight"] = weight
    with pytest.raises(ValidationError):
        EvaluationRubric.model_validate(payload)


@pytest.mark.parametrize("required", [1, 0, "true", None])
def test_requirement_classification_remains_a_strict_boolean(required):
    payload = rubric_payload()
    payload["criteria"][0]["required"] = required
    with pytest.raises(ValidationError):
        EvaluationRubric.model_validate(payload)


@pytest.mark.parametrize("weights", [(0, 0), (60, 39), (60, 60), (60, 39.99999), (60, 40.00001)])
def test_rubric_rejects_totals_outside_existing_tolerance(weights):
    with pytest.raises(ValidationError, match="total 100"):
        EvaluationRubric.model_validate(rubric_payload(weights))


@pytest.mark.parametrize("delta", [-0.5e-6, 0, 0.5e-6])
def test_rubric_and_existing_scoring_share_the_same_sum_tolerance(delta):
    assert WEIGHT_SUM_TOLERANCE == 1e-6
    rubric = EvaluationRubric.model_validate(rubric_payload((60, 40 + delta)))
    assessment = CandidateAssessment.model_validate(assessment_payload(("met", "met")))
    result = score_evaluation(compose_evaluation(rubric, assessment))
    assert result.score == 100
    assert result.assessment_coverage == 100


def test_rubric_rejects_missing_empty_and_duplicate_identifiers_after_stripping():
    payload = rubric_payload()
    del payload["criteria"][0]["criterion_id"]
    with pytest.raises(ValidationError):
        EvaluationRubric.model_validate(payload)
    with pytest.raises(ValidationError):
        EvaluationRubric(criteria=[])
    payload = rubric_payload()
    payload["criteria"][1]["criterion_id"] = " python "
    with pytest.raises(ValidationError, match="unique"):
        EvaluationRubric.model_validate(payload)


@pytest.mark.parametrize("field", ["criterion_id", "explanation"])
@pytest.mark.parametrize("value", [None, "", " \n "])
def test_assessment_reuses_required_text_validation(field, value):
    payload = assessment_payload()
    payload["assessments"][0][field] = value
    with pytest.raises(ValidationError):
        CandidateAssessment.model_validate(payload)


@pytest.mark.parametrize("status", ["met", "partial", "not_met", "unknown"])
def test_assessment_reuses_allowed_statuses_and_known_evidence_requirements(status):
    payload = assessment_payload((status, "unknown"))
    validated = CandidateAssessment.model_validate(payload)
    assert validated.assessments[0].status == status
    payload["assessments"][0]["evidence"] = []
    if status == "unknown":
        assert CandidateAssessment.model_validate(payload).assessments[0].evidence == []
    else:
        with pytest.raises(ValidationError, match="supporting evidence"):
            CandidateAssessment.model_validate(payload)


@pytest.mark.parametrize("status", ["MET", "failed", "unsure", None])
def test_assessment_rejects_unsupported_statuses(status):
    payload = assessment_payload()
    payload["assessments"][0]["status"] = status
    with pytest.raises(ValidationError):
        CandidateAssessment.model_validate(payload)


@pytest.mark.parametrize("evidence", [
    {"source": "pdf", "link_id": str(UUID(int=1)), "quote": "Python"},
    {"source": "scraped_profile", "link_id": None, "quote": "Python"},
    {"source": "pdf", "link_id": None, "quote": " \n "},
])
def test_assessment_reuses_source_reference_and_quote_validation(evidence):
    payload = assessment_payload()
    payload["assessments"][0]["evidence"] = [evidence]
    with pytest.raises(ValidationError):
        CandidateAssessment.model_validate(payload)


@pytest.mark.parametrize("summary", [None, "", " \n "])
def test_assessment_reuses_summary_validation(summary):
    payload = assessment_payload()
    payload["summary"] = summary
    with pytest.raises(ValidationError):
        CandidateAssessment.model_validate(payload)


def test_assessment_rejects_missing_empty_and_duplicate_references():
    with pytest.raises(ValidationError):
        CandidateAssessment(assessments=[], summary="Summary")
    payload = assessment_payload()
    del payload["assessments"][0]["criterion_id"]
    with pytest.raises(ValidationError):
        CandidateAssessment.model_validate(payload)
    payload = assessment_payload()
    payload["assessments"][1]["criterion_id"] = " python "
    with pytest.raises(ValidationError, match="unique"):
        CandidateAssessment.model_validate(payload)


@pytest.mark.parametrize("target, extra", [
    ("rubric", {"summary": "Candidate summary"}),
    ("rubric_criterion", {"status": "met"}),
    ("rubric_criterion", {"evidence": []}),
    ("assessment", {"criteria": []}),
    ("assessment_criterion", {"weight": 100}),
    ("assessment_criterion", {"required": True}),
    ("assessment_criterion", {"name": "Replacement definition"}),
    ("rubric", {"score": 100}),
    ("assessment", {"score": 100}),
    ("assessment", {"assessment_coverage": 100}),
])
def test_stage_outputs_cannot_override_the_other_stage_or_python_scoring(target, extra):
    if target.startswith("rubric"):
        payload = rubric_payload()
        destination = payload["criteria"][0] if target.endswith("criterion") else payload
        destination.update(extra)
        with pytest.raises(ValidationError, match="Extra inputs"):
            EvaluationRubric.model_validate(payload)
    else:
        payload = assessment_payload()
        destination = payload["assessments"][0] if target.endswith("criterion") else payload
        destination.update(extra)
        with pytest.raises(ValidationError, match="Extra inputs"):
            CandidateAssessment.model_validate(payload)


@pytest.mark.parametrize("identifiers, message", [
    (["python"], "missing"), (["python", "unrecognized"], "unknown"),
    (["python", "postgres", "unexpected"], "unknown"),
])
def test_composition_requires_exactly_the_rubric_references(identifiers, message):
    payload = assessment_payload()
    template = payload["assessments"][0]
    payload["assessments"] = [{**template, "criterion_id": identifier} for identifier in identifiers]
    with pytest.raises(ValueError, match=message):
        compose_evaluation(EvaluationRubric.model_validate(rubric_payload()), CandidateAssessment.model_validate(payload))


def test_composition_matches_by_id_in_rubric_order_and_preserves_existing_result_contract():
    rubric = EvaluationRubric.model_validate(rubric_payload())
    assessment = CandidateAssessment.model_validate(assessment_payload())
    assessment.assessments.reverse()
    assessment.assessments[0].evidence[0].source = "scraped_profile"
    assessment.assessments[0].evidence[0].link_id = UUID(int=1)
    before = deepcopy((rubric.model_dump(), assessment.model_dump()))

    composed = compose_evaluation(rubric, assessment)

    assert type(composed) is CandidateEvaluation
    assert [item.criterion_id for item in composed.criteria] == ["python", "postgres"]
    assert [item.status for item in composed.criteria] == ["met", "partial"]
    assert [item.weight for item in composed.criteria] == [60, 40]
    assert [item.required for item in composed.criteria] == [True, False]
    assert composed.criteria[1].evidence[0].link_id == UUID(int=1)
    assert composed.criteria[1].evidence[0].quote == "  PostgreSQL  "
    assert set(composed.model_dump()) == {"criteria", "summary"}
    assert set(composed.criteria[0].model_dump()) == {
        "criterion_id", "name", "description", "weight", "required", "status", "evidence", "explanation",
    }
    assert CandidateEvaluation.model_validate_json(composed.model_dump_json()) == composed
    scored = score_evaluation(composed)
    assert scored.score == 80
    assert scored.assessment_coverage == 100
    assert ScoredCandidateEvaluation.model_validate_json(scored.model_dump_json()) == scored
    assert compose_evaluation(rubric, assessment) == composed
    assert (rubric.model_dump(), assessment.model_dump()) == before
    composed.criteria[1].evidence[0].quote = "Changed output"
    assert (rubric.model_dump(), assessment.model_dump()) == before


def test_composition_matches_normalized_ids_without_altering_requirement_definitions():
    definition = rubric_payload()
    definition["criteria"][0]["criterion_id"] = " python "
    definition["criteria"][0]["name"] = " Python "
    assessment = assessment_payload()
    assessment["assessments"][1]["criterion_id"] = " postgres "
    result = compose_evaluation(
        EvaluationRubric.model_validate(definition), CandidateAssessment.model_validate(assessment),
    )
    assert result.criteria[0].criterion_id == "python"
    assert result.criteria[0].name == "Python"
    assert result.criteria[1].criterion_id == "postgres"
    assert result.criteria[1].required is False


@pytest.mark.parametrize("statuses, weights, score, coverage", [
    (("met", "met"), (60, 40), 100, 100),
    (("partial", "partial"), (60, 40), 50, 100),
    (("not_met", "not_met"), (60, 40), 0, 100),
    (("met", "unknown"), (60, 40), None, 60),
    (("met", "unknown"), (100, 0), None, 100),
    (("not_met", "unknown"), (60, 40), None, 60),
])
def test_composed_results_keep_existing_scoring_and_unknown_semantics(statuses, weights, score, coverage):
    composed = compose_evaluation(
        EvaluationRubric.model_validate(rubric_payload(weights)),
        CandidateAssessment.model_validate(assessment_payload(statuses)),
    )
    result = score_evaluation(composed)
    assert result.score == score
    assert result.assessment_coverage == coverage


@pytest.mark.parametrize("mutation", ["weight", "duplicate_definition", "duplicate_reference", "status", "evidence"])
def test_composition_revalidates_mutated_models(mutation):
    rubric = EvaluationRubric.model_validate(rubric_payload())
    assessment = CandidateAssessment.model_validate(assessment_payload())
    if mutation == "weight":
        rubric.criteria[0].weight = float("nan")
    elif mutation == "duplicate_definition":
        rubric.criteria[1].criterion_id = " python "
    elif mutation == "duplicate_reference":
        assessment.assessments[1].criterion_id = " python "
    elif mutation == "status":
        assessment.assessments[0] = CriterionAssessment.model_construct(
            criterion_id="python", status="invalid", evidence=[], explanation="Reason",
        )
    else:
        assessment.assessments[0].evidence.clear()
    with pytest.raises(ValidationError):
        compose_evaluation(rubric, assessment)


def test_scoring_preserves_controlled_diagnostic_exceptions_for_existing_consumers():
    composed = compose_evaluation(
        EvaluationRubric.model_validate(rubric_payload()), CandidateAssessment.model_validate(assessment_payload()),
    )
    composed.criteria[1].criterion_id = "python"
    with pytest.raises(EvaluationRubricError) as duplicate:
        score_evaluation(composed)
    assert duplicate.value.diagnostic_code == "evaluation_duplicate_criterion_id"
    composed.criteria[1].criterion_id = "postgres"
    composed.criteria[1].weight = 39
    with pytest.raises(EvaluationRubricError) as total:
        score_evaluation(composed)
    assert total.value.diagnostic_code == "evaluation_invalid_weight_total"


@pytest.mark.parametrize("schema, payload", [
    (EvaluationRubric, rubric_payload()), (CandidateAssessment, assessment_payload()),
])
@pytest.mark.parametrize("invalid", [False, True])
def test_both_stage_schemas_work_with_existing_mocked_openai_structured_output(monkeypatch, schema, payload, invalid):
    payload = deepcopy(payload)
    if invalid:
        if schema is EvaluationRubric:
            payload["criteria"][0]["weight"] = 59
        else:
            payload["assessments"][1]["criterion_id"] = "python"
    raw = Response.model_validate({
        "id": "resp_stage", "object": "response", "created_at": 0, "model": "configured-model",
        "status": "completed", "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
        "output": [{"id": "msg_stage", "type": "message", "role": "assistant", "status": "completed",
                    "content": [{"type": "output_text", "text": json.dumps(payload), "annotations": []}]}],
    })

    async def post(path, *, body, options, **kwargs):
        assert path == "/responses"
        assert body["model"] == "configured-model"
        contract = body["text"]["format"]
        assert contract["name"] == schema.__name__
        assert contract["strict"] is True
        for definition in [contract["schema"], *contract["schema"]["$defs"].values()]:
            assert definition["additionalProperties"] is False
            assert set(definition["required"]) == set(definition["properties"])
        return SimpleNamespace(
            content=raw.model_dump_json().encode(), request_id="req_mock",
            parse=lambda: options["post_parser"](raw),
        )

    async def run():
        async with AsyncOpenAI(api_key="test-only-key", max_retries=0) as client:
            request = AsyncMock(side_effect=post)
            monkeypatch.setattr(client.responses, "_post", request)
            try:
                return await OpenAIProvider(client, "configured-model", limiter=asyncio.BoundedSemaphore(4)).generate_structured(
                    instructions="Synthetic stage instructions", input_text="Synthetic input", output_schema=schema,
                    max_output_tokens=4096,
                )
            finally:
                request.assert_awaited_once()

    if invalid:
        with pytest.raises(AIProviderError) as caught:
            asyncio.run(run())
        assert caught.value.category == "semantic_validation"
    else:
        assert asyncio.run(run()) == schema.model_validate(payload)
