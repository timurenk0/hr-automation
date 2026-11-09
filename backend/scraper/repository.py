from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from scraper.models import ScrapeResult


class ScrapeResultRepository:
    """Scrape result queries and atomic writes in a caller-owned transaction."""

    # caller-owned transaction means the code calling a repository decided when to
    # commit or roll back database changes

    def __init__(self, session: Session):
        self.session = session

    def get_by_link_id(self, link_id: UUID) -> ScrapeResult | None:
        statement = select(ScrapeResult).where(ScrapeResult.link_id == link_id)

        return self.session.scalars(statement).one_or_none()

    def get_by_link_ids(self, link_ids: list[UUID]) -> list[ScrapeResult]:
        if not link_ids:
            return []

        statement = (
            select(ScrapeResult)
            .where(ScrapeResult.link_id.in_(list(dict.fromkeys(link_ids))))
            .order_by(ScrapeResult.link_id)
        )

        return list(self.session.scalars(statement))

    def upsert_result(
        self,
        link_id: UUID,
        *,
        provider: str | None,
        status: Literal["succeeded", "failed", "skipped"],
        data: dict[str, Any] | None = None,
        error_code: str | None = None,
        attempted_at: datetime | None = None,
    ) -> ScrapeResult:
        """Record one outcome without committing or erasing successful history."""
        if status not in {"succeeded", "failed", "skipped"}:
            raise ValueError("Invalid persisted scraping status.")
        if status == "succeeded" and (not provider or not isinstance(data, dict)):
            raise ValueError("A successful scrape requires a provider and an object payload.")
        if status == "failed" and not error_code:
            raise ValueError("A failed scrape requires a controlled error code.")

        attempt = attempted_at if attempted_at is not None else datetime.now(timezone.utc)
        if attempt.utcoffset() is None:
            raise ValueError("attempted_at must include a timezone.")
        attempt = attempt.astimezone(timezone.utc)

        succeeded = status == "succeeded"
        statement = insert(ScrapeResult).values(
            link_id=link_id,
            provider=provider,
            status=status,
            data=data if succeeded else None,
            error_code=None if succeeded else error_code,
            attempted_at=attempt,
            scraped_at=attempt if succeeded else None,
        )
        updates = {
            "provider": statement.excluded.provider,
            "status": statement.excluded.status,
            "error_code": statement.excluded.error_code,
            "attempted_at": statement.excluded.attempted_at,
        }
        if succeeded:
            updates["data"] = statement.excluded.data
            updates["scraped_at"] = statement.excluded.scraped_at

        statement = statement.on_conflict_do_update(
            index_elements=[ScrapeResult.link_id], set_=updates,
        ).returning(ScrapeResult)

        return self.session.scalars(
            statement, execution_options={"populate_existing": True},
        ).one()
