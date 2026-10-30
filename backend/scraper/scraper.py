from dataclasses import dataclass
from typing import Protocol, Any, Literal
from uuid import UUID


class Scraper(Protocol):
    async def scrape(self, links: list[str]) -> list[dict[str, Any]]: ...


ProviderId = Literal["github", "linkedin_apify"]


@dataclass(frozen=True, slots=True)
class ScrapeTarget:
    link_id: UUID
    url: str


@dataclass(frozen=True, slots=True)
class ProviderOutcome:
    link_id: UUID
    provider: ProviderId
    status: Literal["succeeded", "failed"]
    data: dict[str, Any] | None = None
    error_code: str | None = None


class ScrapeProvider(Protocol):
    async def execute(self, targets: list[ScrapeTarget]) -> list[ProviderOutcome]: ...
