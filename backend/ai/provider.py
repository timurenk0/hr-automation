from abc import ABC, abstractmethod
import json
import re
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

OutputT = TypeVar("OutputT", bound=BaseModel)

ProviderFailureCategory = Literal[
    "timeout", "rate_limit", "provider", "structured_output", "semantic_validation",
]


def estimate_request_input_tokens(
    *, instructions: str, input_text: str, output_schema: type[BaseModel],
) -> int:
    """Conservative local policy estimate, not a model tokenizer or billing count.

    Count one token per UTF-8 byte of the complete serialized text/schema
    envelope, plus 64 for provider framing. Include escaping, schema metadata,
    and instructions; do not use an English-only characters/4 approximation.
    """
    envelope = {
        "instructions": instructions, "input": input_text,
        "text": {"format": {
            "type": "json_schema", "name": output_schema.__name__, "strict": True,
            "schema": output_schema.model_json_schema(),
        }},
    }
    return len(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 64


class AIInputBudgetError(ValueError):
    """A stage input exceeds policy; carry only safe sizes and a controlled stage."""

    def __init__(self, stage: Literal["rubric", "assessment"], estimated_tokens: int, limit: int):
        super().__init__("AI generation input exceeds its configured budget.")
        self.stage = stage
        self.estimated_tokens = estimated_tokens
        self.limit = limit


def safe_request_id(value: object) -> str | None:
    """Accept bounded OpenAI request IDs, never arbitrary headers or exception text."""
    if isinstance(value, str) and re.fullmatch(r"req_[A-Za-z0-9_-]{1,128}", value):
        return value
    return None


class AIProviderError(Exception):
    """Provider-boundary failure with a controlled category and optional request ID."""

    def __init__(self, category: ProviderFailureCategory, *, request_id: object = None):
        super().__init__("AI provider generation failed.")
        self.category = category
        self.request_id = safe_request_id(request_id)


def validation_failure_category(error: ValidationError) -> ProviderFailureCategory:
    # SDK parsing also runs Pydantic's business validators. Distinguish those
    # failures from missing fields, invalid JSON, wrong types, or forbidden fields.
    semantic_types = {"value_error", "finite_number", "greater_than_equal", "less_than_equal"}
    if any(issue["type"] in semantic_types for issue in error.errors(include_input=False)):
        return "semantic_validation"
    return "structured_output"


class AIProvider(ABC):
    """Abstract interface for AI providers supporting structured generation"""

    @abstractmethod
    async def generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT], max_output_tokens: int,
    ) -> OutputT:
        """Generate a response validated against the supplied Pydantic schema.

        Args:
            instructions: Instructions defining the model's task.
            input_text: Content to analyze.
            output_schema: Pydantic model defining the expected output.
            max_output_tokens: Explicit output cap, including model reasoning tokens.

        Returns:
            An instance of output_schema.

        Raises:
            Provider-specific exceptions when generation or validation fails.
        """
        ...
