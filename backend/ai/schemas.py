from collections.abc import Sequence
import json
import math
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator,
)

#       _________
#      |  O   O  |
#      |    🚽   |
#      |_________|
#          ||
#     SKIBIDI DOP
#          ||
#     POOP OVERLOAD
#          ||
#       💀💀💀


#                                     -++==-----------------==-
#                                    ****+-----------------=+***+
#                                    **+=---------:..:------=+**@
#                                    +==-------*@@@@@@@@@@*==+**@
#                                 -@@@@@@@*++*@@@@@@@@@@@@@%****@
#                                @@@@@@@@@@@**@@@@@@*++*%#@@****@
#                               *@@@*-*@@@@@=*@@@@=@@@@@  @@@***@
#                               -@@@@@@- @@@ -*@@*@@@@@@@.+@@@**%
#                                @@@@@@*.*@* -+**%@@@@@@@%@*:-=*@
#                                @@@@@@@@@#=:-++==*@@@@@*-  :--*@.
#                               :+*@@@*++*%-.-+**+===-----==***%@:
#                              .%*=--=**@#*------*@@@@@@@@@@@@@@@-
#                               *@@@@@@@@@@@@@@@@@**@@@@@@@@@@@@@-
#                                +@@@@@@*@@@@@@@@=  .+@@@@@@@@@@@=
#                                  #*@@@%@@@@@@@@@@@@@%*%@@@@@@@@+
#                                   :*@@@@@@@@@***%@@*+**#@@@@@@@+
#                                    -@@@@@@@@@@@@@*++***%@@@@@@@+
#                                     :@@@@@@@@**+++***%@@#%@@@@@*
#                                      @@@@@@@@%%#@@@@@@%***#@@@@*
#                                     .%@@@@@@@@@@@@@#*******#%@@*
#                                     -+@@@@@@@@@@#***********--*+
#                                     #=@@@@@@@#************@@***=
#                                    #@*@@@@@%************%%@@@**-
#                                    @@@#@@@@*************%%@@@**=
#                                    @@@+@@@@#************#%@@@@**
#                                    @@@+@@@@@%#***********%@@@@%*+
#                                   :@@@+@@@@@@%##*********#@@@%-+=
#                                   %@@@@@@@@@%%#**********#@@@*=+
#                                   @@@@@@@@@@%%##*********#@@%=+:
#                                   *@@@@@@@@@%%###*******#%@@*+*
#                                   @@+ @@@@@@@%%%###**###%@@*-*.
#                                   =@+ @@@@@@@%%%#######%#****#
#                                  .@%@@@@@@@@@@%%%%#####*@@@*%@
#                                   @@%@@@@@@@@@@%%###%@@@@@*@@@
#                                   .*#@@@@@@@@@@@%%%%@@@@@@@@
#                                  :+*@+ @@@@@@@*..=%@@@@@@@=
#                                 =+*@:  %@@@@@@     @@@%@@@
#                               .+*#%    +@@@@@@     #****@%
#                              ++*%*     :@#@@@@     *****@*
#                            =+**@+      :@*#@@@     *****@*
#                           +++*@:       =@**@@@     -****@+
#                         =++*%@          @@@@@%      %@@@@*
#                        +++*@*           @@@@@@      *@@@@@
#                      +++*#@=            #@@@@@      :@@@%@-
#                    =****@@.              @@@@@       @@%@@*
#                  -**+*#@@                #@@@@:      #@@@@*
#                -*****@@#                 :@@@@*      *@@@@=
#              .******@@*                   @@@@*      +@@@@
#             ******%@@+                    @@@@#      .@@@@
#           *******%@@.                     @%@@@       @@@@
#         :******#@@@                      -**%@@%     +%%%@
#        *#****#%@@*                      -+**%@@@@    *+**@*
#      =#*****%@@@=                    :-=****%@@@@@@ -=+***@=
#     #@%**#%@@@@          .**+=-:::--=+****@@@@@@@@*-==+*****
#    #@@@@@@@@@%          ***+***+=+*****@@@@@@#***===++++++**+
#       +@@@@@           :@@#******#@@@@@:       -+********+***+
#                            *%@%%*.           :=**#***@**@*#@*@:
#                                              #@@@**@@**#*-+:



class ScrapedProfileFreshness(BaseModel):
    """Recorded attempt state, without assuming an age-based expiry policy."""

    latest_attempt_status: Literal["succeeded", "failed", "skipped"]
    attempted_at: AwareDatetime
    uses_retained_success: bool


class CandidateScrapedProfile(BaseModel):
    """A saved successful payload tied to its original extracted PDF link."""

    link_id: UUID
    url: str
    provider: Literal["github", "linkedin_apify"] | None
    scraped_at: AwareDatetime
    data: dict[str, Any]
    freshness: ScrapedProfileFreshness


class CandidateContext(BaseModel):
    document_id: UUID
    pdf_text: str
    scraped_profiles: list[CandidateScrapedProfile] = Field(default_factory=list)

    def to_json(self) -> str:
        """Serialize nested payloads with stable key order and no generated timestamps."""
        # JSON-mode serialization can turn nonfinite floats into null. Reject
        # invalid provider data first so different inputs cannot share that hash.
        for profile in self.scraped_profiles:
            json.dumps(profile.data, allow_nan=False)
        return json.dumps(
            self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False,
            allow_nan=False, separators=(",", ":"),
        )


CANDIDATE_EVALUATION_SCHEMA_VERSION = "1"

AssessmentStatus = Literal["met", "partial", "not_met", "unknown"]


class EvaluationEvidence(BaseModel):
    """An exact source excerpt; profile evidence references its saved link UUID."""

    model_config = ConfigDict(extra="forbid")

    source: Literal["pdf", "scraped_profile"]
    link_id: UUID | None
    quote: str = Field(min_length=1)

    @field_validator("quote")
    @classmethod
    def reject_blank_quote(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Evidence quote cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_source_reference(self) -> "EvaluationEvidence":
        if (self.source == "pdf") != (self.link_id is None):
            raise ValueError("Only scraped profile evidence must specify a link_id")
        return self


def _strip_criterion_text(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Criterion text cannot be blank")
    return value


_CriterionText = Annotated[str, Field(min_length=1), AfterValidator(_strip_criterion_text)]


class RubricCriterion(BaseModel):
    """Job-derived criterion definition, without any candidate assessment."""

    model_config = ConfigDict(extra="forbid")

    criterion_id: _CriterionText
    name: _CriterionText
    description: _CriterionText
    weight: float = Field(ge=0, le=100, allow_inf_nan=False, strict=True)
    required: bool = Field(strict=True)


class CriterionAssessment(BaseModel):
    """Candidate evidence for one rubric criterion, referenced by criterion ID."""

    model_config = ConfigDict(extra="forbid")

    criterion_id: _CriterionText
    status: AssessmentStatus
    evidence: list[EvaluationEvidence]
    explanation: _CriterionText

    @model_validator(mode="after")
    def require_evidence_for_known_assessment(self) -> "CriterionAssessment":
        if self.status != "unknown" and not self.evidence:
            raise ValueError("A known assessment requires supporting evidence")
        return self


class EvaluationCriterion(CriterionAssessment, RubricCriterion):
    # Keep the existing flat generated/persisted/public criterion contract while
    # sharing definition and assessment validators with the separate stage schemas.
    pass


WEIGHT_SUM_TOLERANCE = 1e-6

# left the rubric error here intentionally, for easier readability. 

class EvaluationRubricError(ValueError):
    """Keep a controlled diagnostic reason separate from the rejected model output."""

    diagnostic_code: Literal["evaluation_duplicate_criterion_id", "evaluation_invalid_weight_total"]

    def __init__(
        self, message: str, *,
        diagnostic_code: Literal["evaluation_duplicate_criterion_id", "evaluation_invalid_weight_total"],
    ):
        super().__init__(message)
        self.diagnostic_code = diagnostic_code


def validate_rubric_criteria(criteria: Sequence[RubricCriterion]) -> float:
    """Check normalized IDs and the existing weight-total rule after field validation."""
    identifiers = [criterion.criterion_id for criterion in criteria]
    if len(identifiers) != len(set(identifiers)):
        raise EvaluationRubricError(
            "Criterion IDs must be unique", diagnostic_code="evaluation_duplicate_criterion_id",
        )
    total_weight = math.fsum(criterion.weight for criterion in criteria)
    if not math.isclose(total_weight, 100.0, rel_tol=0, abs_tol=WEIGHT_SUM_TOLERANCE):
        raise EvaluationRubricError(
            "Criterion weights must total 100", diagnostic_code="evaluation_invalid_weight_total",
        )
    return total_weight


class EvaluationRubric(BaseModel):
    """Internal structured output for job criteria; not yet used by generation."""

    model_config = ConfigDict(extra="forbid")

    criteria: list[RubricCriterion] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_criteria(self) -> "EvaluationRubric":
        validate_rubric_criteria(self.criteria)
        return self


def _strip_evaluation_summary(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Evaluation summary cannot be blank")
    return value


_EvaluationSummary = Annotated[str, Field(min_length=1), AfterValidator(_strip_evaluation_summary)]


class CandidateAssessment(BaseModel):
    """Internal structured output containing assessments, without rubric definitions."""

    model_config = ConfigDict(extra="forbid")

    assessments: list[CriterionAssessment] = Field(min_length=1)
    summary: _EvaluationSummary

    @model_validator(mode="after")
    def require_unique_references(self) -> "CandidateAssessment":
        identifiers = [assessment.criterion_id for assessment in self.assessments]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Assessment criterion IDs must be unique")
        return self


class CandidateEvaluation(BaseModel):
    """Generated rubric and assessments. Scores are added exclusively by Python."""

    model_config = ConfigDict(extra="forbid")

    criteria: list[EvaluationCriterion] = Field(min_length=1)
    summary: _EvaluationSummary


class ScoredCandidateEvaluation(CandidateEvaluation):
    """Application result with a 0–100 score and weight-based coverage percentage."""

    score: float | None = Field(ge=0, le=100, allow_inf_nan=False)
    assessment_coverage: float = Field(ge=0, le=100, allow_inf_nan=False)


class EvaluateDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_description: str = Field(min_length=1)
    refresh: bool = Field(default=False, strict=True)

    @field_validator("job_description")
    @classmethod
    def normalize_job_description(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Job description cannot be blank")
        return value


class DocumentEvaluationRead(BaseModel):
    """A saved evaluation and its immutable input and generation provenance."""

    id: UUID
    document_id: UUID
    job_description: str
    result: ScoredCandidateEvaluation
    candidate_context: CandidateContext
    job_description_hash: str
    context_hash: str
    model_name: str
    prompt_version: str
    schema_version: str
    created_at: AwareDatetime
