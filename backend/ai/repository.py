from hashlib import sha256
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.models import DocumentAIAnalysis
from ai.schemas.cv_analysis import CVAnalysis


def hash_source_text(analyzed_text: str) -> str:
    """Hash the exact UTF-8 model input, without stripping or normalizing it."""
    return sha256(analyzed_text.encode("utf-8")).hexdigest()


class DocumentAIAnalysisRepository:
    """Analysis persistence in an injected, caller-owned SQLAlchemy session."""

    def __init__(self, session: Session):
        self.session = session

    def create(
        self, document_id: UUID, *, analysis: CVAnalysis, analyzed_text: str,
        model_name: str, prompt_version: str, schema_version: str,
    ) -> DocumentAIAnalysis:
        """Insert a new analysis and flush its generated ID/time without committing."""
        if not analyzed_text.strip():
            raise ValueError("Analyzed text cannot be empty.")
        for name, value, limit in (
            ("model_name", model_name, 255),
            ("prompt_version", prompt_version, 50),
            ("schema_version", schema_version, 50),
        ):
            if not value.strip() or len(value) > limit:
                raise ValueError(f"{name} must be nonblank and at most {limit} characters.")

        saved = DocumentAIAnalysis(
            document_id=document_id, result=analysis.model_dump(mode="json"),
            source_hash=hash_source_text(analyzed_text), model_name=model_name,
            prompt_version=prompt_version, schema_version=schema_version,
        )
        self.session.add(saved)
        self.session.flush()

        return saved

    def get_by_id(self, analysis_id: UUID) -> DocumentAIAnalysis | None:
        return self.session.get(DocumentAIAnalysis, analysis_id)

    def get_latest_for_document(self, document_id: UUID) -> DocumentAIAnalysis | None:
        statement = (
            select(DocumentAIAnalysis)
            .where(DocumentAIAnalysis.document_id == document_id)
            .order_by(DocumentAIAnalysis.created_at.desc(), DocumentAIAnalysis.id.desc())
            .limit(1)
        )

        return self.session.scalars(statement).one_or_none()

    def find_by_cache_key(
        self, document_id: UUID, *, source_hash: str, model_name: str,
        prompt_version: str, schema_version: str,
    ) -> DocumentAIAnalysis | None:
        """Return the newest exact metadata match; repeated runs remain distinct rows."""
        statement = (
            select(DocumentAIAnalysis)
            .where(
                DocumentAIAnalysis.document_id == document_id,
                DocumentAIAnalysis.source_hash == source_hash,
                DocumentAIAnalysis.model_name == model_name,
                DocumentAIAnalysis.prompt_version == prompt_version,
                DocumentAIAnalysis.schema_version == schema_version,
            )
            .order_by(DocumentAIAnalysis.created_at.desc(), DocumentAIAnalysis.id.desc())
            .limit(1)
        )

        return self.session.scalars(statement).one_or_none()

    @staticmethod
    def deserialize_result(saved: DocumentAIAnalysis) -> CVAnalysis:
        """Validate saved JSON as the current CV schema, without a database query."""
        return CVAnalysis.model_validate(saved.result)
