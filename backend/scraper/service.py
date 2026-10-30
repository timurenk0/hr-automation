import asyncio
from dataclasses import dataclass
from typing import Any
from scraper.scraper import Scraper
from utility.types import ExtractedLink

from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper
from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.github_scraper import GithubScraper

from pdf.parser import PDFParser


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


apify = HarvestApiLinkedInScraper(
    ApifyActorRunner("REDACTED")
)
github = GithubScraper()
service = LinkScraperService(
    ScraperContext(
        scrapers={"linkedin": apify, "github": github}, fallback_scraper=apify
    )
)

parser = PDFParser("data/cv2.pdf")
links = parser.parse().links


def main():
    result = asyncio.run(service.scrape_links(links))
    print(result[2].data)
    print("fetched_repos_count:", len(result[1].data["profile"]["repos"]))


if __name__ == "__main__":
    main()
