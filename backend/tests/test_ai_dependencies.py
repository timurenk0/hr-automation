from typing import Annotated
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest

from ai.dependencies import get_ai_service
from ai.schemas import CandidateAssessment, CandidateContext, CandidateEvaluation, EvaluationRubric, ScoredCandidateEvaluation
from ai.service import AIService
from core import lifespan as lifecycle
from core.config import Settings, get_settings
from core.exception_handlers import register_exception_handlers
from tests.test_evaluation_repository import evaluation
from tests.conftest import evaluation_stage_outputs, raw_ai_response


@pytest.mark.parametrize("configured", [True, False])
def test_fastapi_resolves_existing_ai_dependencies_and_optional_client(monkeypatch, configured, evaluation):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    settings = Settings(
        database_url="sqlite://", openai_model="configured-model",
        openai_api_key=SecretStr("test-only-key") if configured else None,
        ai_rubric_max_output_tokens=1234, ai_assessment_max_output_tokens=2345,
    )
    expected = CandidateEvaluation.model_validate(evaluation.model_dump(exclude={"score", "assessment_coverage"}))
    candidate = CandidateContext(document_id=uuid4(), pdf_text="Python")
    client = Mock()
    client.close = AsyncMock()
    client.responses = SimpleNamespace(parse=AsyncMock(
        side_effect=[raw_ai_response(item) for item in evaluation_stage_outputs(expected)],
    ))
    client.responses.with_raw_response = SimpleNamespace(parse=client.responses.parse)
    factory, engine = Mock(return_value=client), Mock()
    monkeypatch.setattr(lifecycle, "get_settings", lambda: settings)
    monkeypatch.setattr(lifecycle, "get_engine", lambda: engine)
    monkeypatch.setattr(lifecycle, "AsyncOpenAI", factory)
    app = FastAPI(lifespan=lifecycle.lifespan)
    app.dependency_overrides[get_settings] = lambda: settings
    register_exception_handlers(app)

    # This test-only route exercises the dependency graph without adding an API.
    @app.get("/evaluate", response_model=ScoredCandidateEvaluation)
    async def evaluate(service: Annotated[AIService, Depends(get_ai_service)]):
        return await service.evaluate_candidate("Python developer", candidate)

    with TestClient(app) as http:
        client.responses.parse.assert_not_awaited()
        response = http.get("/evaluate")

    engine.connect.assert_not_called()
    engine.dispose.assert_called_once_with()
    if configured:
        assert response.status_code == 200
        assert response.json() == evaluation.model_dump(mode="json")
        factory.assert_called_once()
        assert factory.call_args.kwargs["api_key"] == "test-only-key"
        assert factory.call_args.kwargs["max_retries"] == settings.ai_max_retries
        assert factory.call_args.kwargs["timeout"].read == settings.ai_read_timeout_seconds
        assert client.responses.parse.await_count == 2
        assert client.responses.parse.await_args.kwargs["model"] == "configured-model"
        first, second = [call.kwargs for call in client.responses.parse.await_args_list]
        assert first["input"] == "JOB DESCRIPTION:\nPython developer"
        assert first["text_format"] is EvaluationRubric
        assert first["max_output_tokens"] == 1234
        assert second["input"] == (
            f"VALIDATED RUBRIC:\n{evaluation_stage_outputs(expected)[0].model_dump_json()}\n\nCANDIDATE INFORMATION:\n{candidate.to_json()}"
        )
        assert second["text_format"] is CandidateAssessment
        assert second["max_output_tokens"] == 2345
        assert first["truncation"] == second["truncation"] == "disabled"
        client.close.assert_awaited_once_with()
    else:
        assert response.status_code == 503
        assert set(response.json()) == {"error"}
        assert set(response.json()["error"]) == {"code", "message", "details"}
        factory.assert_not_called()
        client.responses.parse.assert_not_awaited()
        client.close.assert_not_awaited()
