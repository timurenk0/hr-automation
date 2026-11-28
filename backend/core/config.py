from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or the root .env."""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(min_length=1, repr=False)
    apify_token: SecretStr | None = Field(default=None, repr=False)

    openai_api_key: SecretStr | None = Field(default=None, repr=False)
    openai_model: str = "gpt-5.4"
    ai_max_retries: int = Field(default=1, ge=0, le=10)
    ai_connect_timeout_seconds: float = Field(default=5, gt=0, allow_inf_nan=False)
    ai_read_timeout_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)
    ai_write_timeout_seconds: float = Field(default=10, gt=0, allow_inf_nan=False)
    ai_pool_timeout_seconds: float = Field(default=5, gt=0, allow_inf_nan=False)
    ai_generation_deadline_seconds: float = Field(default=90, gt=0, allow_inf_nan=False)
    # Development only: log controlled failure codes without input or response data.
    ai_debug_diagnostics: bool = False


# @lru_cache remembers a functions's return value so repeated calls with the same
# arguments can reuse it (basically as tanstack cache)
# since the function takes no arguments, it only need one cache entry.
# Btw each python process has its own cache.
# environment changes won't be picked up until you restart the process
# or call get_settings.cache_clear()
# when cache fills up, it removes the entry that hasn't been used for the longest time.
# the default capacity is 128 argument combinations


@lru_cache
def get_settings() -> Settings:
    """Load and validate settings once, when first requested."""
    # BaseSettings resolves required fields from the environment and .env file.
    return Settings()  # pyright: ignore[reportCallIssue]
