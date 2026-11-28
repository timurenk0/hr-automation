import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi import HTTPException, Request
from pydantic import SecretStr
import pytest
from sqlalchemy import Engine

from ai.dependencies import get_openai_client
from core import lifespan as lifecycle
from core.config import Settings
from main import app


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    settings = Settings(
        database_url="sqlite://", openai_api_key=None, ai_max_retries=2, ai_max_concurrent_requests=2,
    )
    engine = Mock(spec=Engine)
    client = Mock()
    client.close = AsyncMock()
    factory = Mock(return_value=client)
    monkeypatch.setattr(lifecycle, "get_settings", lambda: settings)
    monkeypatch.setattr(lifecycle, "get_engine", lambda: engine)
    monkeypatch.setattr(lifecycle, "AsyncOpenAI", factory)
    return SimpleNamespace(
        settings=settings, engine=engine, client=client, factory=factory,
        request=Request({"type": "http", "app": app}),
    )


@pytest.mark.parametrize("key", [None, "", "   "])
def test_startup_without_ai_credentials_keeps_database_available(context, key):
    context.settings.openai_api_key = SecretStr(key) if key is not None else None

    async def run():
        async with app.router.lifespan_context(app):
            assert app.state.openai_client is None
            assert isinstance(app.state.ai_generation_limiter, asyncio.BoundedSemaphore)
            with pytest.raises(HTTPException) as failure:
                get_openai_client(context.request)
            assert failure.value.status_code == 503
            context.engine.dispose.assert_not_called()
            context.engine.connect.assert_not_called()
            context.factory.assert_not_called()

    asyncio.run(run())

    context.engine.dispose.assert_called_once_with()
    context.client.close.assert_not_awaited()
    assert app.state.ai_generation_limiter is None


@pytest.mark.parametrize("request_failure", [False, True])
def test_shared_client_is_available_until_shutdown_and_resources_are_closed(context, request_failure):
    context.settings.openai_api_key = SecretStr("test-only-key")
    cleanup = []
    context.client.close.side_effect = lambda: cleanup.append("client")
    context.engine.dispose.side_effect = lambda: cleanup.append("engine")

    async def run():
        async with app.router.lifespan_context(app):
            assert get_openai_client(context.request) is context.client
            limiter = app.state.ai_generation_limiter
            await limiter.acquire()
            await limiter.acquire()
            assert limiter.locked()
            limiter.release()
            limiter.release()
            with pytest.raises(ValueError):
                limiter.release()
            context.factory.assert_called_once()
            assert context.factory.call_args.kwargs["api_key"] == "test-only-key"
            assert context.factory.call_args.kwargs["max_retries"] == 2
            timeout = context.factory.call_args.kwargs["timeout"]
            assert timeout.connect == context.settings.ai_connect_timeout_seconds
            assert timeout.read == context.settings.ai_read_timeout_seconds
            assert timeout.write == context.settings.ai_write_timeout_seconds
            assert timeout.pool == context.settings.ai_pool_timeout_seconds
            context.engine.connect.assert_not_called()
            context.client.close.assert_not_awaited()
            context.engine.dispose.assert_not_called()
            if request_failure:
                raise RuntimeError("Application failed")

    if request_failure:
        with pytest.raises(RuntimeError, match="Application failed"):
            asyncio.run(run())
    else:
        asyncio.run(run())

    assert app.state.openai_client is None
    assert app.state.ai_generation_limiter is None
    context.client.close.assert_awaited_once_with()
    context.engine.dispose.assert_called_once_with()
    assert cleanup == ["client", "engine"]


def test_ai_initialization_failure_disposes_database_engine(context):
    context.settings.openai_api_key = SecretStr("test-only-key")
    context.factory.side_effect = RuntimeError("Client initialization failed")

    async def run():
        async with app.router.lifespan_context(app):
            pytest.fail("Startup must fail before serving requests")

    with pytest.raises(RuntimeError, match="Client initialization failed"):
        asyncio.run(run())

    assert app.state.openai_client is None
    assert app.state.ai_generation_limiter is None
    context.engine.dispose.assert_called_once_with()
    context.client.close.assert_not_awaited()


def test_ai_close_failure_still_disposes_database_engine(context):
    context.settings.openai_api_key = SecretStr("test-only-key")
    context.client.close.side_effect = RuntimeError("Client close failed")

    async def run():
        async with app.router.lifespan_context(app):
            assert get_openai_client(context.request) is context.client

    with pytest.raises(RuntimeError, match="Client close failed"):
        asyncio.run(run())

    assert app.state.openai_client is None
    assert app.state.ai_generation_limiter is None
    context.client.close.assert_awaited_once_with()
    context.engine.dispose.assert_called_once_with()


def test_each_lifespan_creates_a_new_limiter_after_restart(context):
    async def run():
        async with app.router.lifespan_context(app):
            first = app.state.ai_generation_limiter
        assert app.state.ai_generation_limiter is None
        async with app.router.lifespan_context(app):
            second = app.state.ai_generation_limiter
            assert first is not second
        assert app.state.ai_generation_limiter is None

    asyncio.run(run())
