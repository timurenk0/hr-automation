from core.exception_handlers import ErrorBody
from scraper.provider_errors import ProviderErrorCode


ERROR_MESSAGES = {
    ProviderErrorCode.MISSING_CREDENTIALS: "The scraping provider is not configured.",
    ProviderErrorCode.PROVIDER_TIMEOUT: "The scraping provider timed out.",
    ProviderErrorCode.PROVIDER_UNAVAILABLE: "The scraping provider is unavailable.",
    ProviderErrorCode.RESOURCE_NOT_FOUND: "The requested provider resource was not found.",
    ProviderErrorCode.INVALID_PROVIDER_RESPONSE: "The scraping provider returned an invalid response.",
    ProviderErrorCode.MISSING_PROVIDER_RESULT: "The scraping provider returned no result for this link.",
    ProviderErrorCode.AMBIGUOUS_PROVIDER_RESULT: "The scraping provider returned conflicting results.",
    ProviderErrorCode.UNSUPPORTED_URL: "This URL has no supported scraping provider.",
    "TIMEOUT": "The scraping provider timed out.",
    "RATE_LIMITED": "The scraping provider temporarily rate-limited the request.",
}


def stored_error_body(code: str | None) -> ErrorBody | None:
    if code is None:
        return None

    safe_code = code if code in ERROR_MESSAGES else ProviderErrorCode.PROVIDER_UNAVAILABLE

    return ErrorBody(code=safe_code, message=ERROR_MESSAGES[safe_code])
