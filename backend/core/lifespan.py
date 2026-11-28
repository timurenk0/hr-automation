from collections.abc import AsyncIterator
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from openai import AsyncOpenAI, Timeout

from core.config import get_settings
from core.database import get_engine
from core.model_registry import load_models


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Own shared clients while services keep ownership of their transactions."""
    load_models()
    app.state.openai_client = None
    app.state.ai_generation_limiter = None

    async with AsyncExitStack() as resources:
        # Creating the cached engine does not connect or run migrations.
        engine = get_engine()
        resources.callback(engine.dispose)

        settings = get_settings()
        # Each application process owns one limiter, shared by all provider
        # instances. Clear it on shutdown and on client initialization failure.
        app.state.ai_generation_limiter = asyncio.BoundedSemaphore(settings.ai_max_concurrent_requests)
        resources.callback(setattr, app.state, "ai_generation_limiter", None)
        api_key = (
            settings.openai_api_key.get_secret_value()
            if settings.openai_api_key is not None else None
        )
        if api_key and api_key.strip():
            client = AsyncOpenAI(
                api_key=api_key, max_retries=settings.ai_max_retries,
                timeout=Timeout(
                    connect=settings.ai_connect_timeout_seconds,
                    read=settings.ai_read_timeout_seconds,
                    write=settings.ai_write_timeout_seconds,
                    pool=settings.ai_pool_timeout_seconds,
                ),
            )
            resources.push_async_callback(client.close)
            app.state.openai_client = client

        try:
            yield
        finally:
            app.state.openai_client = None
