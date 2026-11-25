from typing import Any

from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.provider_errors import ProviderErrorCode, failed_outcome, provider_error_code
from scraper.scraper import ProviderOutcome, ScrapeTarget
from scraper.url_classifier import classify_url

# Candidate fields for a future payload filter. This list is currently unused;
# successful outcomes keep the full profile dictionary returned by the Actor.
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

    # Receive the runner that handles credentials, Actor execution, and dataset reads.
    def __init__(self, runner: ApifyActorRunner):
        self._runner = runner

    # Take saved link IDs and URLs, fetch supported profiles, and return one outcome
    # per target in input order. The calling service handles database persistence.
    async def execute(self, targets: list[ScrapeTarget]) -> list[ProviderOutcome]:
        # Keep classifications aligned with targets, including unsupported URLs.
        # Only LinkedIn /in/<profile> URLs become queries. Equivalent spellings such
        # as /in/Alice/ and /in/alice?trk=public share one canonical query.
        classifications = [classify_url(target.url) for target in targets]
        queries = list(dict.fromkeys(
            item.canonical_url for item in classifications
            if item is not None and item.provider == "linkedin_apify"
        ))
        # Skip the Actor when no supported profiles remain; an empty batch returns [].
        if not queries:
            return [
                failed_outcome(target, "linkedin_apify", ProviderErrorCode.UNSUPPORTED_URL)
                for target in targets
            ]

        try:
            records = await self.scrape(queries)
            # A batch must be a list. Fail supported targets if its shape is wrong,
            # while keeping unsupported targets marked UNSUPPORTED_URL.
            if not isinstance(records, list):
                return [failed_outcome(
                    target, "linkedin_apify",
                    ProviderErrorCode.UNSUPPORTED_URL
                    if item is None or item.provider != "linkedin_apify"
                    else ProviderErrorCode.INVALID_PROVIDER_RESPONSE,
                ) for target, item in zip(targets, classifications)]
        except Exception as error:
            # Convert batch failures into controlled codes for each supported target.
            # Return no raw exception text or partial profile payloads on this path.
            code = provider_error_code(error, "linkedin_apify")
            return [failed_outcome(
                target, "linkedin_apify",
                ProviderErrorCode.UNSUPPORTED_URL
                if item is None or item.provider != "linkedin_apify" else code,
            ) for target, item in zip(targets, classifications)]

        # Index records by normalized profile ID, not by their position in the
        # Actor response: records may arrive reordered, be missing, or be duplicated.
        profiles: dict[str, dict[str, Any]] = {}
        record_errors: dict[str, ProviderErrorCode] = {}
        ambiguous: set[str] = set()
        requested = {
            item.identity for item in classifications
            if item is not None and item.provider == "linkedin_apify"
        }
        malformed = False
        for record in records:
            # Only a top-level linkedinUrl can identify a returned profile. Skip
            # malformed records; valid profiles in the same batch can still succeed.
            if not isinstance(record, dict) or not isinstance(record.get("linkedinUrl"), str):
                malformed = True
                continue
            source = classify_url(record["linkedinUrl"])
            if source is None or source.provider != "linkedin_apify":
                malformed = True
                continue
            # Ignore valid profiles that were not requested instead of assigning
            # their data to a target whose own result is missing.
            if source.identity not in requested:
                continue
            # Identical duplicate dictionaries are accepted. Different dictionaries
            # for the same profile make that identity ambiguous, so neither is chosen.
            if source.identity in profiles and profiles[source.identity] != record:
                ambiguous.add(source.identity)
            else:
                profiles[source.identity] = record
                # Missing status defaults to 200. A 404 means the profile was not
                # found; any other non-200 status or truthy error field is a failure.
                if record.get("status", 200) == 404:
                    record_errors[source.identity] = ProviderErrorCode.RESOURCE_NOT_FOUND
                elif record.get("status", 200) != 200 or record.get("error"):
                    record_errors[source.identity] = ProviderErrorCode.INVALID_PROVIDER_RESPONSE

        # Map matched records back to every original link ID. Multiple links for
        # one profile reuse its result, while failures affect only their own targets.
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
                # Preserve the complete provider payload, including nested fields.
                outcomes.append(ProviderOutcome(
                    target.link_id, "linkedin_apify", "succeeded", profiles[item.identity],
                ))
            else:
                # An unmatched target has a missing result in an otherwise valid
                # batch, or an invalid response if any record could not be identified.
                outcomes.append(failed_outcome(
                    target, "linkedin_apify",
                    ProviderErrorCode.INVALID_PROVIDER_RESPONSE if malformed
                    else ProviderErrorCode.MISSING_PROVIDER_RESULT,
                ))

        return outcomes

    # Send a URL batch to the configured Actor and return its dataset records.
    # URL validation and matching records to link IDs belong to execute().
    async def scrape(self, links: list[str]) -> list[dict[str, Any]]:
        if not links:
            return []

        # Request profile details without email enrichment. The runner owns the
        # network calls and propagates failures for execute() to classify.
        run_input = {
            "profileScraperMode": "Profile details no email ($4 per 1k)",
            "queries": links,
        }

        return await self._runner.run(actor_name=self.ACTOR_NAME, run_input=run_input)
