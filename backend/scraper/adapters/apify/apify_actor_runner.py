from apify_client import ApifyClient
from pydantic import SecretStr, ValidationError
from typing import Any
import asyncio
import httpx

from core.config import get_settings
from scraper.exceptions import ApifyConfigurationError


class ApifyActorRunner:
    def __init__(self, api_token: str | None = None):
        self._api_token = SecretStr(api_token) if api_token is not None else None
        self._client: ApifyClient | None = None

    async def run(
        self, actor_name: str, run_input: dict[str, Any]
    ) -> list[dict[str, Any]]:
        if self._api_token is None:
            try:
                self._api_token = get_settings().apify_token
            except ValidationError:
                raise ApifyConfigurationError() from None

        token = self._api_token.get_secret_value().strip() if self._api_token else ""
        if not token:
            raise ApifyConfigurationError()

        if self._client is None:
            self._client = ApifyClient(token)

        run = await asyncio.to_thread(
            self._client.actor(actor_name).call, run_input=run_input
        )

        if run is None or not run.get("defaultDatasetId"):
            raise RuntimeError("Apify Actor did not return a default dataset.")

        dataset_id = run["defaultDatasetId"]

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"https://api.apify.com/v2/datasets/{dataset_id}/items",
                params={"format": "json"},
                headers={"Authorization": f"Bearer {token}"},
            )
            response.raise_for_status()

            return response.json()
