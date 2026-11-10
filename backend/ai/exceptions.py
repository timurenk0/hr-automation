from core.exception_handlers import ApplicationError


class AIUnavailableError(ApplicationError):
    status_code = 503
    code = "AI_UNAVAILABLE"
    message = "AI generation is not configured."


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
