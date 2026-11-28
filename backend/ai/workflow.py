from collections.abc import Callable
import logging
from uuid import UUID

from anyio.to_thread import run_sync
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai.context import CandidateContextBuilder, prepare_candidate_context
from ai.exceptions import (
    AIEvaluationGenerationError, AIEvaluationNotFoundError,
    AIInvalidCandidateContextError, AIInvalidJobDescriptionError,
)
from ai.models import DocumentEvaluation
from ai.prompts import CANDIDATE_EVALUATION_PROMPT_VERSION
from ai.repository import DocumentEvaluationRepository, hash_source_text
from ai.schemas import (
    CANDIDATE_EVALUATION_SCHEMA_VERSION, CandidateContext,
    DocumentEvaluationRead, ScoredCandidateEvaluation,
)
from ai.service import AIService
from core.exception_handlers import ApplicationError
from pdf.exceptions import PDFNotFoundError, PDFPersistenceError, translate_database_error
from pdf.repository import PDFRepository


logger = logging.getLogger(__name__)


def _evaluation_response(saved: DocumentEvaluation) -> DocumentEvaluationRead:
    return DocumentEvaluationRead(
        id=saved.id, document_id=saved.document_id, job_description=saved.job_description,
        result=DocumentEvaluationRepository.deserialize_result(saved),
        candidate_context=DocumentEvaluationRepository.deserialize_context(saved),
        job_description_hash=saved.job_description_hash, context_hash=saved.context_hash,
        model_name=saved.model_name, prompt_version=saved.prompt_version,
        schema_version=saved.schema_version, created_at=saved.created_at,
    )


class DocumentAIWorkflow:
    """Read/cache, generate without a session, then persist in a fresh transaction."""

    def __init__(
        self, session_factory: Callable[[], Session],
        generation_factory: Callable[[], AIService], *, model_name: str,
        pdf_repository_factory: Callable[[Session], PDFRepository] = PDFRepository,
        context_builder: CandidateContextBuilder | None = None,
        evaluation_repository_factory: Callable[[Session], DocumentEvaluationRepository] = DocumentEvaluationRepository,
        evaluation_prompt_version: str = CANDIDATE_EVALUATION_PROMPT_VERSION,
        evaluation_schema_version: str = CANDIDATE_EVALUATION_SCHEMA_VERSION,
    ):
        self._sessions = session_factory
        self._generation = generation_factory
        self._model = model_name
        self._pdfs = pdf_repository_factory
        self._context = context_builder if context_builder is not None else CandidateContextBuilder(session_factory)
        self._evaluations = evaluation_repository_factory
        self._evaluation_prompt_version = evaluation_prompt_version
        self._evaluation_schema_version = evaluation_schema_version

    async def evaluate_document(
        self, document_id: UUID, job_description: str, refresh: bool = False,
    ) -> DocumentEvaluationRead:
        if not isinstance(job_description, str) or not job_description.strip():
            raise AIInvalidJobDescriptionError()
        job_description = job_description.strip()

        # The builder closes its worker-owned read session before returning a DTO.
        context = await self._context.build_async(document_id)
        try:
            # Use the same projection for injected builders, cache keys, model
            # input and persisted snapshots. Historical reads stay unmodified.
            context = prepare_candidate_context(context)
            context_hash = hash_source_text(context.to_json())
        except (TypeError, ValueError) as error:
            raise AIInvalidCandidateContextError() from error
        if not context.pdf_text and not any(profile.data for profile in context.scraped_profiles):
            raise AIInvalidCandidateContextError()

        if not refresh:
            cached = await run_sync(
                self._read_evaluation_cache, document_id,
                hash_source_text(job_description), context_hash,
            )
            if cached is not None:
                return cached

        # Resolve the shared client lazily, after all read sessions have closed.
        # AIService owns generation, evidence validation, and deterministic scoring.
        try:
            result = await self._generation().evaluate_candidate(job_description, context)
            result = ScoredCandidateEvaluation.model_validate(result)
        except ApplicationError:
            raise
        except Exception as error:
            logger.error("Candidate evaluation failed: %s", type(error).__name__)
            raise AIEvaluationGenerationError() from error

        return await run_sync(self._persist_evaluation, document_id, job_description, context, result)

    async def list_evaluations(self, document_id: UUID) -> list[DocumentEvaluationRead]:
        return await run_sync(self._read_evaluations, document_id, None)

    async def get_evaluation(self, document_id: UUID, evaluation_id: UUID) -> DocumentEvaluationRead:
        return (await run_sync(self._read_evaluations, document_id, evaluation_id))[0]

    def _read_evaluation_cache(
        self, document_id: UUID, job_description_hash: str, context_hash: str,
    ) -> DocumentEvaluationRead | None:
        try:
            with self._sessions() as session:
                saved = self._evaluations(session).find_by_cache_key(
                    document_id, job_description_hash=job_description_hash, context_hash=context_hash,
                    model_name=self._model, prompt_version=self._evaluation_prompt_version,
                    schema_version=self._evaluation_schema_version,
                )
                return _evaluation_response(saved) if saved is not None else None
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error

    def _read_evaluations(
        self, document_id: UUID, evaluation_id: UUID | None,
    ) -> list[DocumentEvaluationRead]:
        try:
            with self._sessions() as session:
                if self._pdfs(session).get_by_id(document_id) is None:
                    raise PDFNotFoundError()
                repository = self._evaluations(session)
                if evaluation_id is None:
                    return [_evaluation_response(saved) for saved in repository.list_for_document(document_id)]
                saved = repository.get_for_document(document_id, evaluation_id)
                if saved is None:
                    raise AIEvaluationNotFoundError()
                return [_evaluation_response(saved)]
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error

    def _persist_evaluation(
        self, document_id: UUID, job_description: str,
        context: CandidateContext, result: ScoredCandidateEvaluation,
    ) -> DocumentEvaluationRead:
        try:
            with self._sessions() as session:
                try:
                    saved = self._evaluations(session).create(
                        document_id, job_description=job_description, candidate_context=context,
                        result=result, model_name=self._model,
                        prompt_version=self._evaluation_prompt_version,
                        schema_version=self._evaluation_schema_version,
                    )
                    response = _evaluation_response(saved)
                    session.commit()
                except Exception:
                    session.rollback()
                    raise
                return response
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error
        except ApplicationError:
            raise
        except Exception as error:
            raise PDFPersistenceError() from error
