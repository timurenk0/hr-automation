from core.exception_handlers import ApplicationError


class AIAnalysisNotFoundError(ApplicationError):
    status_code = 404
    code = "AI_ANALYSIS_NOT_FOUND"
    message = "No saved CV analysis was found for this document."


class AIEmptyTextError(ApplicationError):
    status_code = 422
    code = "AI_EMPTY_TEXT"
    message = "The document has no text to analyze."


class AIUnavailableError(ApplicationError):
    status_code = 503
    code = "AI_UNAVAILABLE"
    message = "AI generation is not configured."


class AIGenerationError(ApplicationError):
    status_code = 502
    code = "AI_GENERATION_FAILED"
    message = "The CV analysis could not be generated."
