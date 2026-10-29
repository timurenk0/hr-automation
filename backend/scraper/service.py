import asyncio
from dataclasses import dataclass
from typing import Any
from scraper.scraper import Scraper
from utility.types import ExtractedLink


@dataclass(frozen=True, slots=True)
class ScraperContext:
    scrapers: dict[str, Scraper]
    fallback_scraper: Scraper


@dataclass(frozen=True, slots=True)
class ScrapedLink:
    url: str
    platform: str
    data: dict[str, Any]


class LinkScraperService:
    def __init__(self, context: ScraperContext):
        self._context = context

    async def scrape_links(self, links: list[ExtractedLink]):
        if not links:
            return []

        grouped_links: dict[str, list[str]] = {}

        for link in links:
            grouped_links.setdefault(link.platform, []).append(link.url)

        async def scrape_group(platform: str, group: list[str]) -> list[ScrapedLink]:
            scraper = self._context.scrapers.get(
                platform, self._context.fallback_scraper
            )

            results = await scraper.scrape(group)

            if len(results) != len(group):
                raise RuntimeError(
                    f"{platform.capitalize()} Scraper returned {len(results)} results for {len(group)} links"
                )

            return [
                ScrapedLink(url=link, platform=platform, data=data)
                for link, data in zip(group, results)
            ]

        batches = await asyncio.gather(
            *[
                scrape_group(platform, group)
                for platform, group in grouped_links.items()
            ]
        )

        return [result for batch in batches for result in batch]
