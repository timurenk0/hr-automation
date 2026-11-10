from collections.abc import Callable
from dataclasses import dataclass
import logging
from uuid import UUID

from anyio.to_thread import run_sync
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai.exceptions import AIAnalysisNotFoundError, AIEmptyTextError, AIGenerationError
from ai.models import DocumentAIAnalysis
from ai.output_schemas import CVAnalysis, CV_ANALYSIS_SCHEMA_VERSION
from ai.prompts import CV_ANALYSIS_PROMPT_VERSION
from ai.repository import DocumentAIAnalysisRepository, hash_source_text
from ai.schemas import DocumentAIAnalysisRead
from ai.service import AIService
from core.exception_handlers import ApplicationError
from pdf.exceptions import PDFNotFoundError, PDFPersistenceError, translate_database_error
from pdf.repository import PDFRepository


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _AnalysisInput:
    text: str
    cached: DocumentAIAnalysisRead | None


def _saved_response(saved: DocumentAIAnalysis) -> DocumentAIAnalysisRead:
    """Copy loaded ORM values into a typed response before the session closes."""
    return DocumentAIAnalysisRead(
        id=saved.id, document_id=saved.document_id,
        result=DocumentAIAnalysisRepository.deserialize_result(saved),
        source_hash=saved.source_hash, model_name=saved.model_name,
        prompt_version=saved.prompt_version, schema_version=saved.schema_version,
        created_at=saved.created_at,
    )


class DocumentAIWorkflow:
    """Read/cache, generate without a session, then persist in a fresh transaction."""

    def __init__(
        self, session_factory: Callable[[], Session],
        generation_factory: Callable[[], AIService], *, model_name: str,
        prompt_version: str = CV_ANALYSIS_PROMPT_VERSION,
        schema_version: str = CV_ANALYSIS_SCHEMA_VERSION,
        pdf_repository_factory: Callable[[Session], PDFRepository] = PDFRepository,
        analysis_repository_factory: Callable[[Session], DocumentAIAnalysisRepository] = DocumentAIAnalysisRepository,
    ):
        self._sessions = session_factory
        self._generation = generation_factory
        self._model = model_name
        self._prompt_version = prompt_version
        self._schema_version = schema_version
        self._pdfs = pdf_repository_factory
        self._analyses = analysis_repository_factory

    async def analyze_document(self, document_id: UUID, refresh: bool = False) -> DocumentAIAnalysisRead:
        snapshot = await run_sync(self._read_input, document_id, refresh)
        if snapshot.cached is not None:
            return snapshot.cached

        # Resolve generation only after cache lookup and read-session cleanup.
        # Log exception types only; provider messages may include sensitive input.
        try:
            analysis = await self._generation().analyze_cv(snapshot.text)
        except ApplicationError:
            raise
        except Exception as error:
            logger.error("CV generation failed: %s", type(error).__name__)
            raise AIGenerationError() from error

        return await run_sync(self._persist, document_id, snapshot.text, analysis)

    async def get_latest_analysis(self, document_id: UUID) -> DocumentAIAnalysisRead:
        return await run_sync(self._read_latest, document_id)

    def _read_input(self, document_id: UUID, refresh: bool) -> _AnalysisInput:
        try:
            with self._sessions() as session:
                document = self._pdfs(session).get_by_id(document_id)
                if document is None:
                    raise PDFNotFoundError()
                text = document.content.strip()
                if not text:
                    raise AIEmptyTextError()

                cached = None
                if not refresh:
                    cached = self._analyses(session).find_by_cache_key(
                        document_id, source_hash=hash_source_text(text), model_name=self._model,
                        prompt_version=self._prompt_version, schema_version=self._schema_version,
                    )
                return _AnalysisInput(text, _saved_response(cached) if cached is not None else None)
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error

    def _read_latest(self, document_id: UUID) -> DocumentAIAnalysisRead:
        try:
            with self._sessions() as session:
                if self._pdfs(session).get_by_id(document_id) is None:
                    raise PDFNotFoundError()
                saved = self._analyses(session).get_latest_for_document(document_id)
                if saved is None:
                    raise AIAnalysisNotFoundError()
                return _saved_response(saved)
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error

    def _persist(self, document_id: UUID, text: str, analysis: CVAnalysis) -> DocumentAIAnalysisRead:
        try:
            with self._sessions() as session:
                try:
                    saved = self._analyses(session).create(
                        document_id, analysis=analysis, analyzed_text=text, model_name=self._model,
                        prompt_version=self._prompt_version, schema_version=self._schema_version,
                    )
                    response = _saved_response(saved)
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
