from datetime import datetime
from typing import Any, TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base

if TYPE_CHECKING:
    from pdf.models import PDFDocument


class DocumentAIAnalysis(Base):
    """Historical CV-analysis table retained for schema and data preservation only."""

    __tablename__ = "document_ai_analyses"
    __table_args__ = (
        Index("ix_document_ai_analyses_latest", "document_id", "created_at", "id"),
        Index(
            "ix_document_ai_analyses_cache", "document_id", "source_hash", "model_name",
            "prompt_version", "schema_version", "created_at", "id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("pdf_documents.id", ondelete="CASCADE"),
    )
    result: Mapped[dict[str, Any]] = mapped_column(
        JSONB(none_as_null=True).with_variant(JSON(none_as_null=True), "sqlite"),
    )
    source_hash: Mapped[str] = mapped_column(String(64))
    model_name: Mapped[str] = mapped_column(String(255))
    prompt_version: Mapped[str] = mapped_column(String(50))
    schema_version: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    document: Mapped["PDFDocument"] = relationship(back_populates="ai_analyses")


class DocumentEvaluation(Base):
    """An immutable job evaluation with the exact candidate input snapshot."""

    __tablename__ = "document_evaluations"
    __table_args__ = (
        Index("ix_document_evaluations_latest", "document_id", "created_at", "id"),
        Index(
            "ix_document_evaluations_cache", "document_id", "job_description_hash",
            "context_hash", "model_name", "prompt_version", "schema_version", "created_at", "id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(ForeignKey("pdf_documents.id", ondelete="CASCADE"))
    job_description: Mapped[str] = mapped_column(Text)
    job_description_hash: Mapped[str] = mapped_column(String(64))
    context_hash: Mapped[str] = mapped_column(String(64))
    candidate_context: Mapped[dict[str, Any]] = mapped_column(
        JSONB(none_as_null=True).with_variant(JSON(none_as_null=True), "sqlite"),
    )
    result: Mapped[dict[str, Any]] = mapped_column(
        JSONB(none_as_null=True).with_variant(JSON(none_as_null=True), "sqlite"),
    )
    model_name: Mapped[str] = mapped_column(String(255))
    prompt_version: Mapped[str] = mapped_column(String(50))
    schema_version: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped["PDFDocument"] = relationship(back_populates="evaluations")
