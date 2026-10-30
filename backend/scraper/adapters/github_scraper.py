from typing import Any

import httpx

from scraper.provider_errors import ProviderErrorCode, failed_outcome, provider_error_code
from scraper.scraper import ProviderOutcome, ScrapeTarget
from scraper.url_classifier import classify_url

class GithubScraper:
    def __init__(self):
        pass

    async def execute(self, targets: list[ScrapeTarget]) -> list[ProviderOutcome]:
        outcomes = []

        for target in targets:
            classification = classify_url(target.url)
            if classification is None or classification.provider != "github":
                outcomes.append(failed_outcome(
                    target, "github", ProviderErrorCode.UNSUPPORTED_URL,
                ))
                continue

            try:
                results = await self.scrape([classification.canonical_url])
                if (
                    not isinstance(results, list) or len(results) != 1
                    or not isinstance(results[0], dict)
                ):
                    outcomes.append(failed_outcome(
                        target, "github", ProviderErrorCode.INVALID_PROVIDER_RESPONSE,
                    ))
                else:
                    outcomes.append(ProviderOutcome(
                        target.link_id, "github", "succeeded", results[0],
                    ))
            except Exception as error:
                outcomes.append(failed_outcome(
                    target, "github", provider_error_code(error, "github"),
                ))

        return outcomes

    async def scrape(self, links: list[str]) -> list[dict[str, Any]]:
        results = []

        for link in links:
            classification = classify_url(link)
            if classification is None or classification.provider != "github":
                raise ValueError("Unsupported GitHub resource URL.")
            link_parts = classification.canonical_url.split("/")
            username = link_parts[3]

            if len(link_parts) > 4:
                repo_name = link_parts[4]
                data = await self.__scrape_repo(username, repo_name)
                result = {"mentioned_repo": data}
            else:
                data = await self.__scrape_profile(username)
                result = {"profile": data}

            results.append(result)

        return results

    @staticmethod
    async def __scrape_repo(username: str, repo_name: str):
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"https://api.github.com/repos/{username}/{repo_name}"
            )
            response.raise_for_status()
            repo_data = response.json()

        async with httpx.AsyncClient() as client:
            branch = repo_data["default_branch"]

            response = await client.get(
                f"https://raw.githubusercontent.com/{username}/{repo_name}/{branch}/README.md"
            )
            response.raise_for_status()
            readme_data = response.content.decode("utf-8")

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"https://api.github.com/repos/{username}/{repo_name}/languages"
            )
            response.raise_for_status()
            language_data = response.json()

        return {
            "languages": language_data,
            "topics": repo_data["topics"] or "",
            "readme": readme_data or "",
        }

    @staticmethod
    async def __scrape_profile(username: str):
        async with httpx.AsyncClient() as client:
            response = await client.get(f"https://api.github.com/users/{username}")
            response.raise_for_status()
            profile_data = response.json()

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"https://api.github.com/users/{username}/repos"
            )
            response.raise_for_status()
            repos_data = response.json()

        profile_data = {
            "username": profile_data["login"],
            "bio": profile_data["bio"],
            "followers": profile_data["followers"],
        }

        repos_data = [
            {
                "name": repo["name"],
                "description": repo["description"] or "",
                "stars": repo["stargazers_count"],
                "language": repo["language"],
                "topics": repo["topics"] or "",
            }
            for repo in repos_data
        ]

        return {"user": profile_data, "repos": repos_data}
