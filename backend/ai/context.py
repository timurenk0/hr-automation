from collections.abc import Callable
from copy import deepcopy
from uuid import UUID

from anyio.to_thread import run_sync
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai.schemas import CandidateContext, CandidateScrapedProfile
from pdf.exceptions import PDFNotFoundError, translate_database_error
from pdf.repository import PDFRepository
from scraper.repository import ScrapeResultRepository
from scraper.url_classifier import classify_url


class CandidateContextBuilder:
    """Materialize PDF text and saved profile payloads without external requests."""

    def __init__(
        self, session_factory: Callable[[], Session], *,
        pdf_repository_factory: Callable[[Session], PDFRepository] = PDFRepository,
        result_repository_factory: Callable[[Session], ScrapeResultRepository] = ScrapeResultRepository,
    ):
        self._sessions = session_factory
        self._pdfs = pdf_repository_factory
        self._results = result_repository_factory

    async def build_async(self, document_id: UUID) -> CandidateContext:
        """Keep session creation, reads, and cleanup together off the event loop."""
        return await run_sync(self.build, document_id)

    def build(self, document_id: UUID) -> CandidateContext:
        """Read one document and batch-load its saved outcomes in a local session."""
        try:
            with self._sessions() as session:
                document = self._pdfs(session).get_by_id(document_id)
                if document is None:
                    raise PDFNotFoundError()

                # get_by_id already eagerly loads links. Sort by the original URL
                # and UUID instead of depending on relationship/database row order.
                links = sorted(document.links, key=lambda link: (link.url, link.id))
                saved = {
                    row.link_id: row
                    for row in self._results(session).get_by_link_ids([link.id for link in links])
                }
                profiles = []
                for link in links:
                    result = saved.get(link.id)
                    # A non-null successful timestamp identifies retained success.
                    # Failed first attempts and missing/malformed payloads are excluded;
                    # an empty dictionary can still be a valid successful payload.
                    if result is None or result.scraped_at is None or not isinstance(result.data, dict):
                        continue

                    classification = classify_url(link.url)
                    if classification is None:
                        continue
                    if result.provider is not None and result.provider != classification.provider:
                        continue

                    # Preserve stored provenance. A skipped attempt may have cleared
                    # provider while retaining successful data; report null, not a guess.
                    profiles.append(CandidateScrapedProfile.model_validate({
                        "link_id": link.id, "url": link.url, "provider": result.provider,
                        "scraped_at": result.scraped_at, "data": deepcopy(result.data),
                        "freshness": {
                            "latest_attempt_status": result.status,
                            "attempted_at": result.attempted_at,
                            "uses_retained_success": result.status != "succeeded",
                        },
                    }))

                return CandidateContext(
                    document_id=document.id, pdf_text=document.content.strip(),
                    scraped_profiles=profiles,
                )
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error
