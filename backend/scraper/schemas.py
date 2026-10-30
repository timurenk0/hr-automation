from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, field_validator

from core.exception_handlers import ErrorBody


class ScrapeDocumentRequest(BaseModel):
    link_ids: list[UUID] | None = None
    refresh: bool = False

    @field_validator("link_ids")
    @classmethod
    def validate_link_ids(cls, value: list[UUID] | None) -> list[UUID] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("link_ids must not be empty.")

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
