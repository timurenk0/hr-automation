import json
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator,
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


class EvaluationCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criterion_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    weight: float = Field(ge=0, le=100, allow_inf_nan=False, strict=True)
    required: bool = Field(strict=True)
    status: AssessmentStatus
    evidence: list[EvaluationEvidence]
    explanation: str = Field(min_length=1)

    @field_validator("criterion_id", "name", "description", "explanation")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Criterion text cannot be blank")
        return value

    @model_validator(mode="after")
    def require_evidence_for_known_assessment(self) -> "EvaluationCriterion":
        if self.status != "unknown" and not self.evidence:
            raise ValueError("A known assessment requires supporting evidence")
        return self


class CandidateEvaluation(BaseModel):
    """Generated rubric and assessments. Scores are added exclusively by Python."""

    model_config = ConfigDict(extra="forbid")

    criteria: list[EvaluationCriterion] = Field(min_length=1)
    summary: str = Field(min_length=1)

    @field_validator("summary")
    @classmethod
    def strip_summary(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Evaluation summary cannot be blank")
        return value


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
