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


class AIEvaluationNotFoundError(ApplicationError):
    status_code = 404
    code = "AI_EVALUATION_NOT_FOUND"
    message = "The evaluation was not found for this document."


class AIInvalidJobDescriptionError(ApplicationError):
    status_code = 422
    code = "AI_INVALID_JOB_DESCRIPTION"
    message = "A nonblank job description is required."


class AIInvalidCandidateContextError(ApplicationError):
    status_code = 422
    code = "AI_INVALID_CANDIDATE_CONTEXT"
    message = "The document has no valid candidate information to evaluate."


class AIEvaluationGenerationError(ApplicationError):
    status_code = 502
    code = "AI_EVALUATION_GENERATION_FAILED"
    message = "The candidate evaluation could not be generated."
