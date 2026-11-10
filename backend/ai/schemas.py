import json
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field

from ai.output_schemas import CVAnalysis


class AnalyzeDocumentRequest(BaseModel):
    refresh: bool = False


class DocumentAIAnalysisRead(BaseModel):
    """A persisted analysis and the input/model versions used to generate it."""

    id: UUID
    document_id: UUID
    result: CVAnalysis
    source_hash: str
    model_name: str
    prompt_version: str
    schema_version: str
    created_at: AwareDatetime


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
        return json.dumps(
            self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False,
            allow_nan=False, separators=(",", ":"),
        )
