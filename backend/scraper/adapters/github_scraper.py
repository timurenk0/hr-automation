from typing import Any
import asyncio
from dataclasses import replace
from urllib.parse import urlparse

import httpx

from scraper.provider_errors import ProviderErrorCode, failed_outcome, provider_error_code
from scraper.scraper import ProviderOutcome, ScrapeTarget
from scraper.url_classifier import classify_url


class GithubScraper:
    __BASE_URL = "https://api.github.com"

    def __init__(self, max_concurrency: int = 5, max_repos_per_profile: int = 10):
        self.__MAX_CONCURRENCY = max_concurrency
        self.__MAX_REPOS_PER_PROFILE = max_repos_per_profile

    # Convert scraping exceptions into controlled outcomes at the provider boundary,
    # keeping failures out of successful payloads and isolating unrelated targets.
    async def execute(self, targets: list[ScrapeTarget]) -> list[ProviderOutcome]:
        outcomes = []
        completed: dict[tuple[str, str, str], ProviderOutcome] = {}

        for target in targets:
            classification = classify_url(target.url)
            if classification is None or classification.provider != "github":
                outcomes.append(failed_outcome(
                    target, "github", ProviderErrorCode.UNSUPPORTED_URL,
                ))
                continue

            resource = (classification.provider, classification.kind, classification.identity)
            if resource in completed:
                outcomes.append(replace(completed[resource], link_id=target.link_id))
                continue

            try:
                results = await self.scrape([classification.canonical_url])
                if (
                    not isinstance(results, list) or len(results) != 1
                    or not isinstance(results[0], dict)
                    or "error" in results[0] or "errors" in results[0]
                ):
                    outcome = failed_outcome(
                        target, "github", ProviderErrorCode.INVALID_PROVIDER_RESPONSE,
                    )
                else:
                    outcome = ProviderOutcome(
                        target.link_id, "github", "succeeded", results[0],
                    )
            except Exception as error:
                outcome = failed_outcome(
                    target, "github", provider_error_code(error, "github"),
                )

            completed[resource] = outcome
            outcomes.append(outcome)

        return outcomes

    async def scrape(self, links: list[str]) -> list[dict[str, Any]]:
        validated_links = []
        for link in links:
            classification = classify_url(link)
            if classification is None or classification.provider != "github":
                raise ValueError("Unsupported GitHub resource URL.")
            validated_links.append(classification.canonical_url)

        if not validated_links:
            return []

        semaphore = asyncio.Semaphore(self.__MAX_CONCURRENCY)
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            tasks = [
                self.__scrape_link(client, link, semaphore)
                for link in validated_links
            ]
            return await asyncio.gather(*tasks)

    # Limit concurrent requests and decode API JSON or plain-text README content.
    # HTTP errors propagate to execute() so failed refreshes retain saved data.
    async def __get_result(
        self,
        client: httpx.AsyncClient,
        url: str,
        semaphore: asyncio.Semaphore,
        is_json: bool = True,
    ) -> Any:
        async with semaphore:
            response = await client.get(url)
            response.raise_for_status()
            return response.json() if is_json else response.text

    async def __scrape_link(
        self, client: httpx.AsyncClient, link: str, semaphore: asyncio.Semaphore
    ) -> dict[str, Any]:
        parsed = urlparse(link)
        parts = parsed.path.strip("/").split("/")

        if parsed.hostname not in {"github.com", "www.github.com"}:
            raise ValueError("Invalid GitHub URL")

        if not parts or not parts[0]:
            raise ValueError("Missing GitHub username")

        username = parts[0]

        # A second validated path segment identifies a repository rather than a profile.
        if len(parts) >= 2:
            repo_name = parts[1]
            data = await self.__scrape_repo(client, username, repo_name, semaphore)

            return {"mentioned_repo": data}

        data = await self.__scrape_profile(client, username, semaphore)

        return {"profile": data}

    async def __scrape_repo(
        self,
        client: httpx.AsyncClient,
        username: str,
        repo_name: str,
        semaphore: asyncio.Semaphore,
    ):
        base = f"{self.__BASE_URL}/repos/{username}/{repo_name}"

        repo_data = await self.__get_result(client, base, semaphore)

        default_branch = repo_data["default_branch"]

        results = await asyncio.gather(
            self.__get_result(client, f"{base}/languages", semaphore),
            self.__get_result(
                client,
                f"https://raw.githubusercontent.com/{username}/{repo_name}/{default_branch}/README.md",
                semaphore,
                False,
            ),
            return_exceptions=True,
        )

        language_data, readme_data = results
        # Await both requests before propagating a failure so no request outlives
        # its client. An incomplete repository is not a cacheable success.
        if isinstance(language_data, BaseException):
            raise language_data
        if isinstance(readme_data, BaseException):
            raise readme_data

        return {
            "languages": language_data,
            "topics": repo_data["topics"] or "",
            "readme": readme_data,
        }

    # Fetch recent non-empty repositories across pages, stopping at the configured
    # profile limit. Failures propagate rather than returning truncated success data.
    async def __fetch_non_empty_repos(
        self, client: httpx.AsyncClient, username: str, semaphore: asyncio.Semaphore
    ) -> list[dict[str, Any]]:
        base = f"{self.__BASE_URL}/users/{username}"
        repos = []
        page = 1
        per_page = 100

        while len(repos) < self.__MAX_REPOS_PER_PROFILE:
            async with semaphore:
                response = await client.get(
                    f"{base}/repos",
                    params={
                        "per_page": per_page,
                        "page": page,
                        "sort": "pushed",
                        "direction": "desc",
                    },
                )
                response.raise_for_status()
                page_data = response.json()

            if not isinstance(page_data, list) or not all(isinstance(repo, dict) for repo in page_data):
                raise ValueError("Invalid GitHub repository list.")

            if not page_data:
                break

            for repo in page_data:
                if repo.get("size", 0) == 0:
                    continue

                repos.append(
                    {
                        "name": repo["name"],
                        "description": repo["description"] or "",
                        "stars": repo["stargazers_count"],
                        "language": repo["language"],
                        "topics": repo["topics"] or "",
                    }
                )

                if len(repos) >= self.__MAX_REPOS_PER_PROFILE:
                    break

            if len(page_data) < per_page:
                break

            page += 1

        return repos

    async def __scrape_profile(
        self, client: httpx.AsyncClient, username: str, semaphore: asyncio.Semaphore
    ):
        base = f"{self.__BASE_URL}/users/{username}"
        results = await asyncio.gather(
            self.__get_result(client, base, semaphore),
            self.__fetch_non_empty_repos(client, username, semaphore),
            return_exceptions=True,
        )

        profile_data, repos = results
        if isinstance(profile_data, BaseException):
            raise profile_data
        if isinstance(repos, BaseException):
            raise repos

        profile = {
            "username": profile_data["login"],
            "bio": profile_data["bio"],
            "followers": profile_data["followers"],
        }

        return {"user": profile, "repos": repos}
