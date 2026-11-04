from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from openai import AsyncOpenAI

from core.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()

    client: AsyncOpenAI | None = None

    if settings.openai_api_key is not None:
        client = AsyncOpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            max_retries=settings.ai_max_retries,
        )

    app.state.openai_client = client

    try:
        yield
    finally:
        if client is not None:
            await client.close()
