import asyncio
import json
import logging
from time import monotonic

from openai import (
    APIResponseValidationError, APIStatusError, APITimeoutError, AsyncOpenAI,
    ContentFilterFinishReasonError, LengthFinishReasonError, RateLimitError,
)
from pydantic import ValidationError

from ai.provider import (
    AIProvider, AIProviderError, OutputT, estimate_request_input_tokens,
    safe_request_id, validation_failure_category,
)


logger = logging.getLogger(__name__)


def _usage_count(usage: object, field: str) -> int | None:
    value = usage.get(field) if isinstance(usage, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


class OpenAIProvider(AIProvider):
    """OpenAI implementation of the structured AI provider interface."""

    def __init__(self, client: AsyncOpenAI, model: str, *, limiter: asyncio.BoundedSemaphore) -> None:
        self._client = client
        self._model = model
        self._limiter = limiter

    async def generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT], max_output_tokens: int,
    ) -> OutputT:
        if not isinstance(max_output_tokens, int) or isinstance(max_output_tokens, bool) or max_output_tokens <= 0:
            raise ValueError("Output token budget must be a positive integer")
        stage = {"EvaluationRubric": "rubric", "CandidateAssessment": "assessment"}.get(
            output_schema.__name__, "structured",
        )
        started = monotonic()
        wait_started = started
        permit_wait_ms = None
        sdk_duration_ms = 0.0
        category, request_id = "provider", None
        reason = "provider_error"
        input_tokens = output_tokens = total_tokens = None
        estimate = estimate_request_input_tokens(
            instructions=instructions, input_text=input_text, output_schema=output_schema,
        )
        try:
            # This SDK wrapper invokes responses.parse once but defers its output
            # parser, so truncated JSON cannot hide usage, status, or request IDs.
            wait_started = monotonic()
            async with self._limiter:
                sdk_started = monotonic()
                permit_wait_ms = (sdk_started - wait_started) * 1000
                try:
                    # Hold one permit across SDK retries/backoff; never across
                    # validation/scoring, database work, or the next stage.
                    raw_response = await self._client.responses.with_raw_response.parse(
                        model=self._model, instructions=instructions, input=input_text,
                        text_format=output_schema, max_output_tokens=max_output_tokens, truncation="disabled",
                    )
                finally:
                    sdk_duration_ms = (monotonic() - sdk_started) * 1000
            request_id = safe_request_id(raw_response.request_id)
            body = json.loads(raw_response.content)
            if not isinstance(body, dict):
                reason = "invalid_schema"
                raise AIProviderError("structured_output", request_id=request_id)
            usage = body.get("usage")
            input_tokens = _usage_count(usage, "input_tokens")
            output_tokens = _usage_count(usage, "output_tokens")
            total_tokens = _usage_count(usage, "total_tokens")
            if body.get("status") != "completed":
                details = body.get("incomplete_details")
                incomplete_reason = details.get("reason") if isinstance(details, dict) else None
                reason = "incomplete"
                if incomplete_reason == "max_output_tokens":
                    reason = "output_token_limit"
                elif incomplete_reason == "content_filter":
                    reason = "content_filter"
                raise AIProviderError("structured_output", request_id=request_id)
            output = body.get("output")
            if not isinstance(output, list):
                reason = "invalid_schema"
                raise AIProviderError("structured_output", request_id=request_id)
            for item in output:
                if not isinstance(item, dict):
                    reason = "invalid_schema"
                    raise AIProviderError("structured_output", request_id=request_id)
                if item.get("type") != "message":
                    continue
                if item.get("status") != "completed":
                    reason = "incomplete"
                    raise AIProviderError("structured_output", request_id=request_id)
                content = item.get("content")
                if not isinstance(content, list):
                    reason = "invalid_schema"
                    raise AIProviderError("structured_output", request_id=request_id)
                if any(isinstance(part, dict) and part.get("type") == "refusal" for part in content):
                    reason = "refused"
                    raise AIProviderError("structured_output", request_id=request_id)
            if output_tokens is not None and output_tokens > max_output_tokens:
                reason = "output_token_limit"
                raise AIProviderError("structured_output", request_id=request_id)
            response = raw_response.parse()
            parsed_output = response.output_parsed
            if response.status != "completed" or parsed_output is None:
                reason = "missing_output"
                raise AIProviderError("structured_output", request_id=request_id)
            category, reason = "succeeded", "completed"
            return parsed_output
        except asyncio.CancelledError:
            category = reason = "cancelled"
            raise
        except AIProviderError as error:
            category, request_id = error.category, error.request_id
            raise
        except Exception as error:
            request_id = safe_request_id(getattr(error, "request_id", None)) or request_id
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
            reason = "output_token_limit" if isinstance(error, LengthFinishReasonError) else category
            raise AIProviderError(category, request_id=request_id) from error
        finally:
            if permit_wait_ms is None:
                permit_wait_ms = (monotonic() - wait_started) * 1000
            # Never log inputs, outputs, headers, URLs, exception text or tracebacks.
            logger.log(
                logging.INFO if category in {"succeeded", "cancelled"} else logging.WARNING,
                "AI provider stage=%s duration_ms=%.1f category=%s request_id=%s reason=%s "
                "estimated_input_tokens=%d max_output_tokens=%d provider_input_tokens=%s "
                "provider_output_tokens=%s provider_total_tokens=%s permit_wait_ms=%.1f sdk_duration_ms=%.1f",
                stage, (monotonic() - started) * 1000, category, request_id or "-",
                reason, estimate, max_output_tokens,
                input_tokens if input_tokens is not None else "-",
                output_tokens if output_tokens is not None else "-",
                total_tokens if total_tokens is not None else "-",
                permit_wait_ms, sdk_duration_ms,
            )
