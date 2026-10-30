from typing import Any

from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.provider_errors import ProviderErrorCode, failed_outcome, provider_error_code
from scraper.scraper import ProviderOutcome, ScrapeTarget
from scraper.url_classifier import classify_url

# Review these candidate fields before projecting LinkedIn results.
fields_to_fetch = [
    "location???",
    "industry",
    "profileTopEducation",
    "experience",
    "certifications",
    "projects",
    "receivedRecommendations",
    "skills",
    "courses",
    "interests???",
]


class HarvestApiLinkedInScraper:
    ACTOR_NAME = "harvestapi/linkedin-profile-scraper"

    def __init__(self, runner: ApifyActorRunner):
        self._runner = runner

    async def execute(self, targets: list[ScrapeTarget]) -> list[ProviderOutcome]:
        classifications = [classify_url(target.url) for target in targets]
        queries = list(dict.fromkeys(
            item.canonical_url for item in classifications
            if item is not None and item.provider == "linkedin_apify"
        ))
        if not queries:
            return [
                failed_outcome(target, "linkedin_apify", ProviderErrorCode.UNSUPPORTED_URL)
                for target in targets
            ]

        try:
            records = await self.scrape(queries)
            if not isinstance(records, list):
                return [failed_outcome(
                    target, "linkedin_apify",
                    ProviderErrorCode.UNSUPPORTED_URL
                    if item is None or item.provider != "linkedin_apify"
                    else ProviderErrorCode.INVALID_PROVIDER_RESPONSE,
                ) for target, item in zip(targets, classifications)]
        except Exception as error:
            code = provider_error_code(error, "linkedin_apify")
            return [failed_outcome(
                target, "linkedin_apify",
                ProviderErrorCode.UNSUPPORTED_URL
                if item is None or item.provider != "linkedin_apify" else code,
            ) for target, item in zip(targets, classifications)]

        profiles: dict[str, dict[str, Any]] = {}
        record_errors: dict[str, ProviderErrorCode] = {}
        ambiguous: set[str] = set()
        requested = {
            item.identity for item in classifications
            if item is not None and item.provider == "linkedin_apify"
        }
        malformed = False
        for record in records:
            if not isinstance(record, dict) or not isinstance(record.get("linkedinUrl"), str):
                malformed = True
                continue
            source = classify_url(record["linkedinUrl"])
            if source is None or source.provider != "linkedin_apify":
                malformed = True
                continue
            if source.identity not in requested:
                continue
            if source.identity in profiles and profiles[source.identity] != record:
                ambiguous.add(source.identity)
            else:
                profiles[source.identity] = record
                if record.get("status", 200) == 404:
                    record_errors[source.identity] = ProviderErrorCode.RESOURCE_NOT_FOUND
                elif record.get("status", 200) != 200 or record.get("error"):
                    record_errors[source.identity] = ProviderErrorCode.INVALID_PROVIDER_RESPONSE

        outcomes = []
        for target, item in zip(targets, classifications):
            if item is None or item.provider != "linkedin_apify":
                outcomes.append(failed_outcome(
                    target, "linkedin_apify", ProviderErrorCode.UNSUPPORTED_URL,
                ))
            elif item.identity in ambiguous:
                outcomes.append(failed_outcome(
                    target, "linkedin_apify", ProviderErrorCode.AMBIGUOUS_PROVIDER_RESULT,
                ))
            elif item.identity in record_errors:
                outcomes.append(failed_outcome(
                    target, "linkedin_apify", record_errors[item.identity],
                ))
            elif item.identity in profiles:
                outcomes.append(ProviderOutcome(
                    target.link_id, "linkedin_apify", "succeeded", profiles[item.identity],
                ))
            else:
                outcomes.append(failed_outcome(
                    target, "linkedin_apify",
                    ProviderErrorCode.INVALID_PROVIDER_RESPONSE if malformed
                    else ProviderErrorCode.MISSING_PROVIDER_RESULT,
                ))

        return outcomes

    async def scrape(self, links: list[str]) -> list[dict[str, Any]]:
        if not links:
            return []

        run_input = {
            "profileScraperMode": "Profile details no email ($4 per 1k)",
            "queries": links,
        }

        return await self._runner.run(actor_name=self.ACTOR_NAME, run_input=run_input)
