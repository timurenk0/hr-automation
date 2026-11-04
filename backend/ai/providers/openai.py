from typing import TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel

from ai.providers.base import AIProvider


class OpenAIProvider(AIProvider):
    """OpenAI implemnetation of the structured AI provider interface"""

    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self._client = client
        self._model = model

    async def generate_structured(self, *, instructinos, input_text, output_schema):
        response = await self._client.responses.parse(
            model=self._model,
            instructions=instructinos,
            input=input_text,
            text_format=output_schema,
        )

        parsed_output = response.output_parsed

        if parsed_output is None:
            raise RuntimeError(
                "OpenAI returned no structured output. The response may have been refused or incomplete"
            )

        return parsed_output
