import asyncio
import json
import logging
from time import monotonic

from openai import (
    APIResponseValidationError, APIStatusError, APITimeoutError, AsyncOpenAI,
    ContentFilterFinishReasonError, LengthFinishReasonError, RateLimitError,
)
from pydantic import ValidationError

from ai.provider import AIProvider, AIProviderError, OutputT, safe_request_id, validation_failure_category


logger = logging.getLogger(__name__)


class OpenAIProvider(AIProvider):
    """OpenAI implementation of the structured AI provider interface."""

    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self._client = client
        self._model = model

    async def generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT]
    ) -> OutputT:
        stage = {"EvaluationRubric": "rubric", "CandidateAssessment": "assessment"}.get(
            output_schema.__name__, "structured",
        )
        started = monotonic()
        category, request_id = "provider", None
        try:
            response = await self._client.responses.parse(
                model=self._model, instructions=instructions, input=input_text,
                text_format=output_schema,
            )
            request_id = safe_request_id(getattr(response, "_request_id", None))
            parsed_output = response.output_parsed
            if response.status != "completed" or parsed_output is None:
                raise AIProviderError("structured_output", request_id=request_id)
            category = "succeeded"
            return parsed_output
        except asyncio.CancelledError:
            category = "cancelled"
            raise
        except AIProviderError as error:
            category = error.category
            raise
        except Exception as error:
            request_id = safe_request_id(getattr(error, "request_id", None))
            if isinstance(error, APIResponseValidationError):
                request_id = safe_request_id(error.response.headers.get("x-request-id"))
            if isinstance(error, (APITimeoutError, TimeoutError)) or (
                isinstance(error, APIStatusError) and error.status_code in {408, 504}
            ):
                category = "timeout"
            elif isinstance(error, RateLimitError):
                category = "rate_limit"
            elif isinstance(error, ValidationError):
                category = validation_failure_category(error)
            elif isinstance(error, (
                APIResponseValidationError, json.JSONDecodeError,
                LengthFinishReasonError, ContentFilterFinishReasonError,
            )):
                category = "structured_output"
            else:
                category = "provider"
            raise AIProviderError(category, request_id=request_id) from error
        finally:
            # Never log inputs, outputs, headers, URLs, exception text or tracebacks.
            logger.log(
                logging.INFO if category in {"succeeded", "cancelled"} else logging.WARNING,
                "AI provider stage=%s duration_ms=%.1f category=%s request_id=%s",
                stage, (monotonic() - started) * 1000, category, request_id or "-",
            )
