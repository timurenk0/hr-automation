from hashlib import sha256
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.models import DocumentEvaluation
from ai.schemas import CandidateContext, ScoredCandidateEvaluation


def hash_source_text(analyzed_text: str) -> str:
    """Hash the exact UTF-8 model input, without stripping or normalizing it."""
    return sha256(analyzed_text.encode("utf-8")).hexdigest()


class DocumentEvaluationRepository:
    """Append-only job evaluations; the caller owns the injected transaction."""

    def __init__(self, session: Session):
        self.session = session

    def create(
        self, document_id: UUID, *, job_description: str,
        candidate_context: CandidateContext, result: ScoredCandidateEvaluation,
        model_name: str, prompt_version: str, schema_version: str,
    ) -> DocumentEvaluation:
        job_description = job_description.strip()
        if not job_description:
            raise ValueError("Job description cannot be blank")
        if candidate_context.document_id != document_id:
            raise ValueError("Candidate context must belong to the document")
        for name, value, limit in (
            ("model_name", model_name, 255),
            ("prompt_version", prompt_version, 50),
            ("schema_version", schema_version, 50),
        ):
            if not value.strip() or len(value) > limit:
                raise ValueError(f"{name} must be nonblank and at most {limit} characters")

        saved = DocumentEvaluation(
            document_id=document_id, job_description=job_description,
            job_description_hash=hash_source_text(job_description),
            context_hash=hash_source_text(candidate_context.to_json()),
            candidate_context=candidate_context.model_dump(mode="json"),
            result=result.model_dump(mode="json"), model_name=model_name,
            prompt_version=prompt_version, schema_version=schema_version,
        )
        self.session.add(saved)
        self.session.flush()
        return saved

    def get_for_document(self, document_id: UUID, evaluation_id: UUID) -> DocumentEvaluation | None:
        return self.session.scalars(select(DocumentEvaluation).where(
            DocumentEvaluation.document_id == document_id,
            DocumentEvaluation.id == evaluation_id,
        )).one_or_none()

    def list_for_document(self, document_id: UUID) -> list[DocumentEvaluation]:
        statement = (
            select(DocumentEvaluation).where(DocumentEvaluation.document_id == document_id)
            .order_by(DocumentEvaluation.created_at.desc(), DocumentEvaluation.id.desc())
        )
        return list(self.session.scalars(statement))

    def find_by_cache_key(
        self, document_id: UUID, *, job_description_hash: str, context_hash: str,
        model_name: str, prompt_version: str, schema_version: str,
    ) -> DocumentEvaluation | None:
        statement = (
            select(DocumentEvaluation).where(
                DocumentEvaluation.document_id == document_id,
                DocumentEvaluation.job_description_hash == job_description_hash,
                DocumentEvaluation.context_hash == context_hash,
                DocumentEvaluation.model_name == model_name,
                DocumentEvaluation.prompt_version == prompt_version,
                DocumentEvaluation.schema_version == schema_version,
            )
            .order_by(DocumentEvaluation.created_at.desc(), DocumentEvaluation.id.desc())
            .limit(1)
        )
        return self.session.scalars(statement).one_or_none()

    @staticmethod
    def deserialize_result(saved: DocumentEvaluation) -> ScoredCandidateEvaluation:
        return ScoredCandidateEvaluation.model_validate(saved.result)

    @staticmethod
    def deserialize_context(saved: DocumentEvaluation) -> CandidateContext:
        return CandidateContext.model_validate(saved.candidate_context)
