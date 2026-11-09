from typing import Annotated

from fastapi import Depends, HTTPException, Request
from openai import AsyncOpenAI

from ai.providers.base import AIProvider
from ai.providers.openai import OpenAIProvider
from ai.service import AIService
from core.config import Settings, get_settings


def get_openai_client(request: Request) -> AsyncOpenAI:
    client: AsyncOpenAI | None = request.app.state.openai_client

    if client is None:
        raise HTTPException(status_code=503, detail="AI provider is not configured")

    return client


def get_ai_provider(
    client: Annotated[AsyncOpenAI, Depends(get_openai_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AIProvider:
    return OpenAIProvider(client=client, model=settings.openai_model)


def get_ai_service(
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
) -> AIService:
    return AIService(provider)
