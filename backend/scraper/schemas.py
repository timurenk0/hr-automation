from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from core.exception_handlers import ErrorBody


class ScrapeDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link_ids: Literal["all"] | Annotated[list[UUID], Field(min_length=1)] = Field(
        description="Required selection: the exact string 'all' or a nonempty array of this document's saved link UUIDs.",
    )
    refresh: bool = Field(
        default=False, strict=True,
        description="JSON boolean. True executes supported links again; false reuses saved successful payloads.",
    )

    @field_validator("link_ids")
    @classmethod
    def validate_link_ids(cls, value: Literal["all"] | list[UUID]) -> Literal["all"] | list[UUID]:
        if value == "all":
            return value
        return list(dict.fromkeys(value))


class ScrapeStatus(StrEnum):
    NOT_SCRAPED = "not_scraped"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class ScrapeLinkResult(BaseModel):
    link_id: UUID
    url: str
    platform: str
    supported: bool
    status: ScrapeStatus
    data: dict[str, Any] | None = None
    error: ErrorBody | None = None
    attempted_at: AwareDatetime | None = None
    scraped_at: AwareDatetime | None = None


class ScrapeDocumentResponse(BaseModel):
    document_id: UUID
    results: list[ScrapeLinkResult]
