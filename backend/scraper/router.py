from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from core.exception_handlers import error_responses
from pdf.exceptions import PDFDatabaseUnavailableError, PDFNotFoundError, PDFPersistenceError
from scraper.dependencies import get_scrape_document_service
from scraper.exceptions import InvalidLinkSelectionError
from scraper.schemas import ScrapeDocumentRequest, ScrapeDocumentResponse
from scraper.service import ScrapeDocumentService


router = APIRouter(tags=["Scraping"])


@router.post(
    "/pdf/{document_id}/scrape",
    response_model=ScrapeDocumentResponse,
    operation_id="scrape_pdf_document",
    description=(
        "Require link_ids as the literal 'all' or a nonempty array of saved link UUIDs. "
        "Reuse cached data unless refresh is requested. "
        "Wait for results to be persisted; individual provider failures return HTTP 200."
    ),
    responses=error_responses(
        PDFNotFoundError, InvalidLinkSelectionError,
        PDFDatabaseUnavailableError, PDFPersistenceError,
    ),
)
async def scrape_document(
    document_id: UUID,
    request: ScrapeDocumentRequest,
    service: Annotated[ScrapeDocumentService, Depends(get_scrape_document_service)],
) -> ScrapeDocumentResponse:
    return await service.scrape_document(
        document_id, link_ids=None if request.link_ids == "all" else request.link_ids,
        refresh=request.refresh,
    )


@router.get(
    "/pdf/{document_id}/scrape",
    response_model=ScrapeDocumentResponse,
    operation_id="get_pdf_scrape_results",
    description=(
        "Retrieve saved scraping outcomes for every document link. "
        "Never execute providers or modify saved results."
    ),
    responses=error_responses(
        PDFNotFoundError, PDFDatabaseUnavailableError, PDFPersistenceError,
    ),
)
async def get_document_results(
    document_id: UUID,
    service: Annotated[ScrapeDocumentService, Depends(get_scrape_document_service)],
) -> ScrapeDocumentResponse:
    return await service.get_document_results(document_id)
