from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from ai.dependencies import get_document_ai_workflow
from ai.exceptions import (
    AIEvaluationNotFoundError, AIEvaluationProviderError, AIEvaluationRateLimitError,
    AIEvaluationSemanticValidationError, AIEvaluationStructuredOutputError, AIEvaluationTimeoutError,
    AIUnavailableError,
    AIInvalidCandidateContextError, AIInvalidJobDescriptionError,
    AIAssessmentInputTooLargeError, AIRubricInputTooLargeError,
)
from ai.schemas import (
    DocumentEvaluationRead, EvaluateDocumentRequest,
)
from ai.workflow import DocumentAIWorkflow
from core.exception_handlers import error_responses
from pdf.exceptions import PDFDatabaseUnavailableError, PDFNotFoundError, PDFPersistenceError


router = APIRouter(tags=["AI"])


@router.post(
    "/pdf/{document_id}/evaluations", response_model=DocumentEvaluationRead,
    operation_id="evaluate_pdf_candidate",
    description="Reuse a matching job evaluation or await generation, scoring, and persistence. Refresh saves a new record.",
    responses=error_responses(
        PDFNotFoundError, AIInvalidJobDescriptionError, AIInvalidCandidateContextError,
        AIUnavailableError, AIEvaluationTimeoutError, AIEvaluationRateLimitError,
        AIRubricInputTooLargeError, AIAssessmentInputTooLargeError,
        AIEvaluationProviderError, AIEvaluationStructuredOutputError, AIEvaluationSemanticValidationError,
        PDFDatabaseUnavailableError, PDFPersistenceError,
    ),
)
async def evaluate_document(
    document_id: UUID, request: EvaluateDocumentRequest,
    workflow: Annotated[DocumentAIWorkflow, Depends(get_document_ai_workflow)],
) -> DocumentEvaluationRead:
    return await workflow.evaluate_document(document_id, request.job_description, refresh=request.refresh)


@router.get(
    "/pdf/{document_id}/evaluations", response_model=list[DocumentEvaluationRead],
    operation_id="list_pdf_evaluations",
    description="List saved job evaluations, newest first, without generation or database writes.",
    responses=error_responses(PDFNotFoundError, PDFDatabaseUnavailableError, PDFPersistenceError),
)
async def list_evaluations(
    document_id: UUID,
    workflow: Annotated[DocumentAIWorkflow, Depends(get_document_ai_workflow)],
) -> list[DocumentEvaluationRead]:
    return await workflow.list_evaluations(document_id)


@router.get(
    "/pdf/{document_id}/evaluations/{evaluation_id}", response_model=DocumentEvaluationRead,
    operation_id="get_pdf_evaluation",
    description="Retrieve one saved job evaluation belonging to this document without generation or writes.",
    responses=error_responses(
        PDFNotFoundError, AIEvaluationNotFoundError, PDFDatabaseUnavailableError, PDFPersistenceError,
    ),
)
async def get_evaluation(
    document_id: UUID, evaluation_id: UUID,
    workflow: Annotated[DocumentAIWorkflow, Depends(get_document_ai_workflow)],
) -> DocumentEvaluationRead:
    return await workflow.get_evaluation(document_id, evaluation_id)
