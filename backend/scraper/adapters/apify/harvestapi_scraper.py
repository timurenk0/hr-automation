from typing import Any
from adapters.apify.apify_actor_runner import ApifyActorRunner

# REVIEW WHICH FIELDS TO FETCH FROM LINKEDIN
# RUNNING THIS FILE WILL CREATE A FILE "output.json" WHERE ALL THESE
# FIELDS CAN BE FOUND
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


class HarvestApiScraper:
    ACTOR_NAME = "harvestapi/linkedin-profile-scraper"

    def __init__(self, runner: ApifyActorRunner):
        self._runner = runner

    async def scrape(self, links: list[str]) -> list[dict[str, Any]]:
        if not links:
            return []

        run_input = {
            "profileScraperMode": "Profile details no email ($4 per 1k)",
            "queries": links,
        }

        return await self._runner.run(actor_name=self.ACTOR_NAME, run_input=run_input)
