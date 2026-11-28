from collections.abc import Callable
import asyncio
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from openai import AsyncOpenAI
from sqlalchemy.orm import Session

from ai.adapters.openai import OpenAIProvider
from ai.context import CandidateContextBuilder
from ai.exceptions import AIUnavailableError
from ai.provider import AIProvider
from ai.service import AIService
from ai.workflow import DocumentAIWorkflow
from core.config import Settings, get_settings
from core.database import SessionLocal, get_engine


def get_openai_client(request: Request) -> AsyncOpenAI:
    client: AsyncOpenAI | None = request.app.state.openai_client

    if client is None:
        raise HTTPException(status_code=503, detail="AI provider is not configured")

    return client


def get_ai_generation_limiter(request: Request) -> asyncio.BoundedSemaphore:
    limiter: asyncio.BoundedSemaphore | None = getattr(request.app.state, "ai_generation_limiter", None)
    if limiter is None:
        raise AIUnavailableError()
    return limiter


def get_ai_provider(
    client: Annotated[AsyncOpenAI, Depends(get_openai_client)],
    settings: Annotated[Settings, Depends(get_settings)],
    limiter: Annotated[asyncio.BoundedSemaphore, Depends(get_ai_generation_limiter)],
) -> AIProvider:
    return OpenAIProvider(client=client, model=settings.openai_model, limiter=limiter)


def get_ai_service(
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AIService:
    return AIService(
        provider, development_diagnostics=settings.ai_debug_diagnostics,
        rubric_max_input_tokens=settings.ai_rubric_max_input_tokens,
        rubric_max_output_tokens=settings.ai_rubric_max_output_tokens,
        assessment_max_input_tokens=settings.ai_assessment_max_input_tokens,
        assessment_max_output_tokens=settings.ai_assessment_max_output_tokens,
    )


def get_ai_session_factory() -> Callable[[], Session]:
    def session_factory() -> Session:
        return SessionLocal(bind=get_engine())

    return session_factory


def get_ai_generation_factory(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Callable[[], AIService]:
    client: AsyncOpenAI | None = request.app.state.openai_client

    def generation_factory() -> AIService:
        if client is None:
            raise AIUnavailableError()
        # Resolve the lifespan resource only on a generation cache miss. Read-only
        # operations need neither this dependency nor an available permit.
        provider = get_ai_provider(client, settings, get_ai_generation_limiter(request))
        return get_ai_service(provider, settings)

    return generation_factory


def get_candidate_context_builder(
    sessions: Annotated[Callable[[], Session], Depends(get_ai_session_factory)],
) -> CandidateContextBuilder:
    return CandidateContextBuilder(sessions)


def get_document_ai_workflow(
    sessions: Annotated[Callable[[], Session], Depends(get_ai_session_factory)],
    generation: Annotated[Callable[[], AIService], Depends(get_ai_generation_factory)],
    settings: Annotated[Settings, Depends(get_settings)],
    context_builder: Annotated[CandidateContextBuilder, Depends(get_candidate_context_builder)],
) -> DocumentAIWorkflow:
    return DocumentAIWorkflow(
        sessions, generation, model_name=settings.openai_model, context_builder=context_builder,
        generation_deadline_seconds=settings.ai_generation_deadline_seconds,
    )
