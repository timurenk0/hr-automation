from typing import Any
import asyncio
import base64
from urllib.parse import urlparse

import httpx

from scraper.provider_errors import ProviderErrorCode, failed_outcome, provider_error_code
from scraper.scraper import ProviderOutcome, ScrapeTarget
from scraper.url_classifier import classify_url

# Error handling here preserves error messages and returns them along with the result to not block the workflow
# Errors are later returned in a separate "errors" field
class GithubScraper:
    __BASE_URL = "https://api.github.com"

    def __init__(self, max_concurrency: int = 5, max_repos_per_profile: int = 10):
        self.__MAX_CONCURRENCY = max_concurrency
        self.__MAX_REPOS_PER_PROFILE = max_repos_per_profile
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
        validated_links = []
        for link in links:
            classification = classify_url(link)
            if classification is None or classification.provider != "github":
                raise ValueError("Unsupported GitHub resource URL.")
            validated_links.append(classification.canonical_url)

        if not validated_links:
            return []

        semaphore = asyncio.Semaphore(self.__MAX_CONCURRENCY)
        async with httpx.AsyncClient() as client:
            tasks = [
                self.__scrape_link(client, link, semaphore)
                for link in validated_links
            ]
            return await asyncio.gather(*tasks)

    # Isolated result returning http response.
    # Accepts is_json bool parameter (true by default)
    # Made as an edge case for README response, as it is returned as plain text, not json
    async def __get_result(
        self,
        client: httpx.AsyncClient,
        url: str,
        semaphore: asyncio.Semaphore,
        is_json: bool = True,
    ) -> dict[str, Any]:
        async with semaphore:
            response = await client.get(url)
            response.raise_for_status()
            return response.json() if is_json else response.text

    async def __scrape_link(
        self, client: httpx.AsyncClient, link: str, semaphore: asyncio.Semaphore
    ) -> dict[str, Any]:
        try:
            parsed = urlparse(link)
            parts = parsed.path.strip("/").split("/")

            if parsed.hostname not in {"github.com", "www.github.com"}:
                raise ValueError("Invalid Github URl")

            if not parts or not parts[0]:
                raise ValueError("Missing Github username")

            username = parts[0]

            # When repo name is present in the link, the parts length becomes greater
            if len(parts) >= 2:
                repo_name = parts[1]
                data = await self.__scrape_repo(client, username, repo_name, semaphore)

                return {"mentioned_repo": data}

            data = await self.__scrape_profile(client, username, semaphore)

            return {"profile": data}

        except Exception as e:
            return {"url": link, "error": str(e)}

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
        print("Default branch:", default_branch)
        print(
            "Full readme url:",
            f"https://raw.githubusercontent.com/{username}/{repo_name}/{default_branch}/README.md",
        )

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
        errors = {}

        if isinstance(language_data, Exception):
            errors["languages"] = str(language_data)
            language_data = {}

        if isinstance(readme_data, Exception):
            errors["readme"] = str(readme_data)
            readme = ""
        else:
            readme = readme_data

        result = {
            "languages": language_data,
            "topics": repo_data["topics"] or "",
            "readme": readme,
        }

        if errors:
            result["errors"] = errors

        return result

    async def __fetch_non_empty_repos(
        self, client: httpx.AsyncClient, username: str, semaphore: asyncio.Semaphore
    ) -> tuple[list[dict[str, Any]], str | None]:
        base = f"{self.__BASE_URL}/users/{username}"
        repos = []
        page = 1
        per_page = 100
        error = None

        while len(repos) < self.__MAX_REPOS_PER_PROFILE:
            try:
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

            except httpx.HTTPError as e:
                error = str(e)
                break

            if not page_data:
                break

            for repo in page_data:
                if repo.get("size", 0) == 0:
                    continue

                repos.append(
                    {
                        "name": repo["name"],
                        "descrition": repo["description"] or "",
                        "stars": repo["stargazers_count"],
                        "language": repo["language"],
                        "topics": repo["topics"] or [],
                    }
                )

                if len(repos) >= self.__MAX_REPOS_PER_PROFILE:
                    break

            if len(page_data) < per_page:
                break

            page += 1

        return repos, error

    async def __scrape_profile(
        self, client: httpx.AsyncClient, username: str, semaphore: asyncio.Semaphore
    ):
        base = f"{self.__BASE_URL}/users/{username}"
        results = await asyncio.gather(
            self.__get_result(client, base, semaphore),
            self.__fetch_non_empty_repos(client, username, semaphore),
            return_exceptions=True,
        )

        profile_data, repos_results = results
        errors = {}

        if isinstance(profile_data, Exception):
            errors["profile"] = str(profile_data)
            profile = None
        else:
            profile = {
                "username": profile_data["login"],
                "bio": profile_data["bio"],
                "followers": profile_data["followers"],
            }

        if isinstance(repos_results, Exception):
            errors["repos"] = str(repos_results)
            repos = []
        else:
            repos, repos_error = repos_results

            if repos_error:
                errors["repos"] = repos_error

        result = {"profile": profile, "repos": repos}

        if errors:
            result["errors"] = errors

        return result
