import asyncio
import json
import sys
from pathlib import Path

from openai import AsyncOpenAI


from ai.providers.openai import OpenAIProvider
from ai.tasks.cv_analysis import CVAnalysisTask
from core.config import get_settings
from pdf.parser import PDFParser


# In console from backend directory run `python ai\main.py "C:\path\to\file.pdf"`
# or `python -m ai.main "C:\path\to\file.pdf" if you're a loser like me`
async def main():
    settings = get_settings()

    if settings.openai_api_key is None:
        raise RuntimeError("OPENAI_API_KEY is not configured")

    if len(sys.argv) < 2:
        raise ValueError("Usage: python test_cv_analysis.py <path-to-cv.pdf>")

    cv_path = Path(sys.argv[1])

    if not cv_path.is_file():
        raise FileNotFoundError(f"CV file not found: {cv_path}")

    parsed = PDFParser(cv_path).parse()

    if not parsed.content.strip():
        raise ValueError("No extractable text found in pdf")

    print(f"Extracted {len(parsed.content)} characters")
    print(f"Found {len(parsed.links)} links")
    print("Running CV analysis...")

    async with AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        max_retries=settings.ai_max_retries,
    ) as client:
        provider = OpenAIProvider(client=client, model=settings.openai_model)

        task = CVAnalysisTask(provider)
        result = await task.execute(parsed.content)

    print("\nCV ANALYSIS RESULT:\n")
    print(json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
