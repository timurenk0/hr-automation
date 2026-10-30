from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper
from scraper.adapters.github_scraper import GithubScraper
from scraper.scraper import ScrapeProvider
from scraper.url_classifier import URLClassification, classify_url


class ProviderRegistry:
    def __init__(
        self, *, github: ScrapeProvider | None = None,
        linkedin_apify: ScrapeProvider | None = None,
    ):
        self._github = github if github is not None else GithubScraper()
        self._linkedin = (
            linkedin_apify if linkedin_apify is not None
            else HarvestApiLinkedInScraper(ApifyActorRunner())
        )

    def classify(self, url: str) -> URLClassification | None:
        return classify_url(url)

    def resolve(self, classification: URLClassification | None) -> ScrapeProvider | None:
        if classification is None or classify_url(classification.canonical_url) != classification:
            return None
        if classification.provider == "github":
            return self._github
        if classification.provider == "linkedin_apify":
            return self._linkedin

        return None
