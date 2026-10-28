from apify_client import ApifyClient
from typing import Any
import asyncio
import httpx


class ApifyActorRunner:
    def __init__(self, api_token: str):
        self._API_TOKEN = api_token
        self._client = ApifyClient(api_token)

    async def run(
        self, actor_name: str, run_input: dict[str, Any]
    ) -> list[dict[str, Any]]:
        run = await asyncio.to_thread(
            self._client.actor(actor_name).call, run_input=run_input
        )

        dataset_id = run.storage_ids.datasets.default

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"https://api.apify.com/v2/datasets/{dataset_id}/items",
                params={"format": "json"},
                headers={"Authorization": f"Bearer {self._API_TOKEN}"},
            )
            response.raise_for_status()

            return response.json()
