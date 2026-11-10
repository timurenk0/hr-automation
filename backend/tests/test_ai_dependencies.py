from typing import Annotated
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest

from ai.dependencies import get_ai_service
from ai.schemas.cv_analysis import CandidateIdentity, CVAnalysis
from ai.service import AIService
from core import lifespan as lifecycle
from core.config import Settings, get_settings
from core.exception_handlers import register_exception_handlers


@pytest.mark.parametrize("configured", [True, False])
def test_fastapi_resolves_existing_ai_dependencies_and_optional_client(monkeypatch, configured):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    settings = Settings(
        database_url="sqlite://", openai_model="configured-model",
        openai_api_key=SecretStr("test-only-key") if configured else None,
    )
    expected = CVAnalysis(identity=CandidateIdentity(name="Alice"))
    client = Mock()
    client.close = AsyncMock()
    client.responses = SimpleNamespace(parse=AsyncMock(
        return_value=SimpleNamespace(output_parsed=expected),
    ))
    factory, engine = Mock(return_value=client), Mock()
    monkeypatch.setattr(lifecycle, "get_settings", lambda: settings)
    monkeypatch.setattr(lifecycle, "get_engine", lambda: engine)
    monkeypatch.setattr(lifecycle, "AsyncOpenAI", factory)
    app = FastAPI(lifespan=lifecycle.lifespan)
    app.dependency_overrides[get_settings] = lambda: settings
    register_exception_handlers(app)

    # This test-only route exercises the dependency graph without adding an API.
    @app.get("/analysis", response_model=CVAnalysis)
    async def analyze(service: Annotated[AIService, Depends(get_ai_service)]):
        return await service.analyze_cv("  Alice  ")

    with TestClient(app) as http:
        client.responses.parse.assert_not_awaited()
        response = http.get("/analysis")

    engine.connect.assert_not_called()
    engine.dispose.assert_called_once_with()
    if configured:
        assert response.status_code == 200
        assert response.json() == expected.model_dump(mode="json")
        factory.assert_called_once_with(api_key="test-only-key", max_retries=settings.ai_max_retries)
        client.responses.parse.assert_awaited_once()
        assert client.responses.parse.await_args.kwargs["model"] == "configured-model"
        assert client.responses.parse.await_args.kwargs["input"] == "Alice"
        assert client.responses.parse.await_args.kwargs["text_format"] is CVAnalysis
        client.close.assert_awaited_once_with()
    else:
        assert response.status_code == 503
        assert set(response.json()) == {"error"}
        assert set(response.json()["error"]) == {"code", "message", "details"}
        factory.assert_not_called()
        client.responses.parse.assert_not_awaited()
        client.close.assert_not_awaited()
