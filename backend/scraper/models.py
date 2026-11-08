from datetime import datetime
from typing import Any, TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, JSON, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base

if TYPE_CHECKING:
    from pdf.models import PDFLink


class ScrapeResult(Base):
    """Latest scraping outcome, retaining the last successful provider payload."""

    __tablename__ = "scrape_results"
    __table_args__ = (
        CheckConstraint(
            "status IN ('succeeded', 'failed', 'skipped')",
            name="ck_scrape_results_status",
        ),
    )

    link_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("pdf_links.id", ondelete="CASCADE"), primary_key=True,
    )
    provider: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))
    # none_as_null stores python None as SQL NULL, rather than the 
    # JSON value null. .with_variant produces a copy of this type object
    # that will utilize the given type when applied to the dialect of the given name
    data: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True).with_variant(JSON(none_as_null=True), "sqlite"),
    )
    error_code: Mapped[str | None] = mapped_column(String(100))
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    scraped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    link: Mapped["PDFLink"] = relationship(back_populates="scrape_result")
