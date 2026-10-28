from dataclasses import dataclass
from scraper.scraper import Scraper


@dataclass(frozen=True)
class ScraperContext:
    scraper: Scraper


class LinkScraperService:
    def __init__(self, context: ScraperContext):
        self._context = context

    async def scrape_links(self, links: list[str]):
        return await self._context.scraper.scrape(links)
