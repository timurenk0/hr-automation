from enum import StrEnum
import logging
import traceback

from apify_client.errors import ApifyApiError
import httpx
import impit

from scraper.exceptions import ApifyConfigurationError
from scraper.scraper import ProviderId, ProviderOutcome, ScrapeTarget


logger = logging.getLogger(__name__)


class ProviderErrorCode(StrEnum):
    MISSING_CREDENTIALS = "MISSING_CREDENTIALS"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    INVALID_PROVIDER_RESPONSE = "INVALID_PROVIDER_RESPONSE"
    MISSING_PROVIDER_RESULT = "MISSING_PROVIDER_RESULT"
    AMBIGUOUS_PROVIDER_RESULT = "AMBIGUOUS_PROVIDER_RESULT"
    UNSUPPORTED_URL = "UNSUPPORTED_URL"


class ProviderFailure(RuntimeError):
    def __init__(self, code: ProviderErrorCode, message: str | None = None):
        self.code = code
        super().__init__(message or code.value)


def failed_outcome(
    target: ScrapeTarget, provider: ProviderId, code: ProviderErrorCode,
) -> ProviderOutcome:
    return ProviderOutcome(target.link_id, provider, "failed", error_code=code.value)


def provider_error_code(error: Exception, provider: ProviderId) -> ProviderErrorCode:
    if isinstance(error, ProviderFailure):
        return error.code
    if isinstance(error, ApifyConfigurationError):
        return ProviderErrorCode.MISSING_CREDENTIALS
    if isinstance(error, (TimeoutError, httpx.TimeoutException, impit.TimeoutException)):
        return ProviderErrorCode.PROVIDER_TIMEOUT
    if isinstance(error, httpx.HTTPStatusError):
        if provider == "github" and error.response.status_code == 404:
            return ProviderErrorCode.RESOURCE_NOT_FOUND
        return ProviderErrorCode.PROVIDER_UNAVAILABLE
    if isinstance(error, (httpx.RequestError, impit.RequestError, ApifyApiError)):
        return ProviderErrorCode.PROVIDER_UNAVAILABLE
    frames = " -> ".join(
        f"{frame.name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)
    )
    logger.error(
        "Unexpected %s provider error (%s) at %s", provider, type(error).__name__, frames,
    )

    if isinstance(error, (ValueError, KeyError, UnicodeError, TypeError)):
        return ProviderErrorCode.INVALID_PROVIDER_RESPONSE

    return ProviderErrorCode.PROVIDER_UNAVAILABLE
