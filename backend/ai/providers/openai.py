from openai import AsyncOpenAI

from ai.providers.base import AIProvider, OutputT


class OpenAIProvider(AIProvider):
    """OpenAI implementation of the structured AI provider interface."""

    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self._client = client
        self._model = model

    async def generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT]
    ) -> OutputT:
        response = await self._client.responses.parse(
            model=self._model,
            instructions=instructions,
            input=input_text,
            text_format=output_schema,
        )

        parsed_output = response.output_parsed

        if parsed_output is None:
            raise RuntimeError(
                "OpenAI returned no structured output. The response may have been refused or incomplete"
            )

        return parsed_output
