from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

OutputT = TypeVar("OutputT", bound=BaseModel)


class AIProvider(ABC):
    """Abstract interface for AI providers supporting structured generation"""

    @abstractmethod
    async def generate_structured(
        self, *, instructions: str, input_text: str, output_schema: type[OutputT]
    ) -> OutputT:
        """Generate a response validated against the supplied Pydantic schema.

        Args:
            instructions: Instructions defining the model's task.
            input_text: Content to analyze.
            output_schema: Pydantic model defining the expected output.

        Returns:
            An instance of output_schema.

        Raises:
            Provider-specific exceptions when generation or validation fails.
        """
        ...
