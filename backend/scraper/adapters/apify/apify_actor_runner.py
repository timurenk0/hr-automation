import asyncio
import re
from typing import Any

from apify_client import ApifyClientAsync
import httpx
from pydantic import SecretStr, ValidationError

from core.config import get_settings
from scraper.exceptions import ApifyConfigurationError
from scraper.provider_errors import ProviderErrorCode, ProviderFailure


class ApifyActorRunner:
    ACTOR_TIMEOUT_SECONDS = 300
    HTTP_TIMEOUT_SECONDS = 30

    def __init__(self, api_token: str | None = None):
        self._api_token = SecretStr(api_token) if api_token is not None else None
        self._client: ApifyClientAsync | None = None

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
            self._client = ApifyClientAsync(
                token, max_retries=0, timeout_secs=self.HTTP_TIMEOUT_SECONDS,
            )

        async with asyncio.timeout(self.ACTOR_TIMEOUT_SECONDS + self.HTTP_TIMEOUT_SECONDS):
            run = await self._client.actor(actor_name).call(
                run_input=run_input, timeout_secs=self.ACTOR_TIMEOUT_SECONDS,
                wait_secs=self.ACTOR_TIMEOUT_SECONDS, logger=None,
            )

        if not isinstance(run, dict):
            raise ProviderFailure(
                ProviderErrorCode.INVALID_PROVIDER_RESPONSE,
                "Apify Actor did not return a default dataset.",
            )
        if run.get("status") in {"TIMED-OUT", "TIMING-OUT", "RUNNING", "READY"}:
            raise ProviderFailure(ProviderErrorCode.PROVIDER_TIMEOUT)
        if run.get("status") in {"FAILED", "ABORTED", "ABORTING"}:
            raise ProviderFailure(ProviderErrorCode.PROVIDER_UNAVAILABLE)
        if not run.get("defaultDatasetId"):
            raise ProviderFailure(
                ProviderErrorCode.INVALID_PROVIDER_RESPONSE,
                "Apify Actor did not return a default dataset.",
            )
        if run.get("status") != "SUCCEEDED":
            raise ProviderFailure(ProviderErrorCode.INVALID_PROVIDER_RESPONSE)

        dataset_id = run["defaultDatasetId"]
        if (
            not isinstance(dataset_id, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]+", dataset_id)
        ):
            raise ProviderFailure(ProviderErrorCode.INVALID_PROVIDER_RESPONSE)

        async with httpx.AsyncClient(
            timeout=self.HTTP_TIMEOUT_SECONDS, follow_redirects=False,
        ) as client:
            response = await client.get(
                f"https://api.apify.com/v2/datasets/{dataset_id}/items",
                params={"format": "json"},
                headers={"Authorization": f"Bearer {token}"},
            )
            response.raise_for_status()

            items = response.json()
            if not isinstance(items, list):
                raise ProviderFailure(ProviderErrorCode.INVALID_PROVIDER_RESPONSE)

            return items
