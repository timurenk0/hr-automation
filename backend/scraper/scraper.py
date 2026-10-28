from typing import Protocol, Any


class Scraper(Protocol):
    async def scrape(self, links: list[str]) -> list[dict[str, Any]]: ...
