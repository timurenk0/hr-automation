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


class AIRubricInputTooLargeError(ApplicationError):
    status_code = 413
    code = "AI_RUBRIC_INPUT_TOO_LARGE"
    message = "The job description exceeds the rubric generation input budget."


class AIAssessmentInputTooLargeError(ApplicationError):
    status_code = 413
    code = "AI_ASSESSMENT_INPUT_TOO_LARGE"
    message = "The candidate context and rubric exceed the assessment input budget."


class AIEvaluationTimeoutError(ApplicationError):
    status_code = 504
    code = "AI_EVALUATION_TIMEOUT"
    message = "The candidate evaluation timed out."


class AIEvaluationRateLimitError(ApplicationError):
    status_code = 429
    code = "AI_EVALUATION_RATE_LIMITED"
    message = "The AI provider is rate limited. Please try again later."


class AIEvaluationProviderError(ApplicationError):
    status_code = 502
    code = "AI_EVALUATION_PROVIDER_FAILED"
    message = "The AI provider could not complete the evaluation."


class AIEvaluationStructuredOutputError(ApplicationError):
    status_code = 502
    code = "AI_EVALUATION_STRUCTURED_OUTPUT_FAILED"
    message = "The AI provider returned an invalid structured response."


class AIEvaluationSemanticValidationError(ApplicationError):
    status_code = 502
    code = "AI_EVALUATION_SEMANTIC_VALIDATION_FAILED"
    message = "The generated evaluation failed validation."
