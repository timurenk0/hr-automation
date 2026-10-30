from collections.abc import Callable
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from core.database import SessionLocal, get_engine
from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper
from scraper.adapters.github_scraper import GithubScraper
from scraper.provider_registry import ProviderRegistry
from scraper.service import ScrapeDocumentService


def get_scrape_session_factory() -> Callable[[], Session]:
    def session_factory() -> Session:
        return SessionLocal(bind=get_engine())

    return session_factory


def get_github_scraper() -> GithubScraper:
    return GithubScraper()


def get_apify_actor_runner() -> ApifyActorRunner:
    return ApifyActorRunner()


def get_linkedin_scraper(
    runner: Annotated[ApifyActorRunner, Depends(get_apify_actor_runner)],
) -> HarvestApiLinkedInScraper:
    return HarvestApiLinkedInScraper(runner)


def get_provider_registry(
    github: Annotated[GithubScraper, Depends(get_github_scraper)],
    linkedin: Annotated[HarvestApiLinkedInScraper, Depends(get_linkedin_scraper)],
) -> ProviderRegistry:
    return ProviderRegistry(github=github, linkedin_apify=linkedin)


def get_scrape_document_service(
    session_factory: Annotated[Callable[[], Session], Depends(get_scrape_session_factory)],
    registry: Annotated[ProviderRegistry, Depends(get_provider_registry)],
) -> ScrapeDocumentService:
    return ScrapeDocumentService(session_factory, registry)
