from apify_client import ApifyClient
import httpx
import json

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


class Scraper:
    client: ApifyClient | None = None
    API_TOKEN = "REDACTED"

    def __init__(self):
        self.client = ApifyClient(self.API_TOKEN)
        pass

    async def scrape(self, links: list[str]):
        link = links[0]

        run_input = {
            "profileScraperMode": "Profile details no email ($4 per 1k)",
            "queries": links,
        }

        run = self.client.actor("harvestapi/linkedin-profile-scraper").call(
            run_input=run_input
        )

        dataset_id = run.storage_ids.datasets.default
        dataset_url = (
            f"https://api.apify.com/v2/datasets/{dataset_id}/items?format=json"
        )

        async with httpx.AsyncClient() as client:
            response = await client.get(
                dataset_url,
                headers={
                    "Authorization": f"Bearer {self.API_TOKEN}",
                    "Content-Type": "application/json",
                },
            )
            response.raise_for_status()
            return response.json()


async def main():
    scraper = Scraper()
    return await scraper.scrape(["https://www.linkedin.com/in/yang-liu-bb725630/"])


if __name__ == "__main__":
    import asyncio

    result = asyncio.run(main())
    # print(result)
    with open("output.json", "w") as file:
        json.dump(result, file, indent=4)
