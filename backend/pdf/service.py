from io import BytesIO
from uuid import UUID, uuid4, NAMESPACE_DNS

from sqlalchemy.exc import SQLAlchemyError

from pdf.exceptions import (
    PDFEmptyUploadError,
    PDFInvalidFilenameError,
    translate_database_error,
)
from pdf.models import PDFDocument, PDFLink
from pdf.parser import PDFParser
from pdf.repository import PDFRepository
from pdf.schemas import PDFDocumentRead
from utility.text_normalizer import normalize_text

from utility.temp_links_storage import add_item


class PDFService:
    """Coordinate extraction and persistence using a request-scoped repository."""

    # Receive a repository with the request's database session so reads and
    # writes share that session and this service can control the transaction.
    def __init__(self, repository: PDFRepository):
        self.repository = repository

    def save_document(self, filename: str, pdf_bytes: bytes):
        if not filename.strip():
            raise PDFInvalidFilenameError()
        if not pdf_bytes:
            raise PDFEmptyUploadError()

        parsed = PDFParser(BytesIO(pdf_bytes)).parse()

        uuid = uuid4()
        item = {"links": [link.url for link in parsed.links], "filename": filename}
        add_item(uuid, item)
        return

    # Take the upload's filename and bytes, extract and save its content and
    # links, then return a response schema after the transaction commits.
    def create_document(self, filename: str, pdf_bytes: bytes) -> PDFDocumentRead:
        # Reject blank filenames and empty uploads before parsing or writing.
        # The shared exception handler maps these feature errors to HTTP responses.
        if not filename.strip():
            raise PDFInvalidFilenameError()
        if not pdf_bytes:
            raise PDFEmptyUploadError()

        # Parse the uploaded bytes through a file-like stream before any writes.
        # Invalid PDFs fail here without creating document or link records.
        parsed = PDFParser(BytesIO(pdf_bytes)).parse()

        # Normalize extracted text and turn each extracted link into a child
        # record. Keep original URLs and normalized hostnames from the parser;
        # empty content and an empty link list are valid results.
        document = PDFDocument(
            filename=filename,
            content=normalize_text(parsed.content),
            links=[
                PDFLink(platform=link.platform, url=link.url) for link in parsed.links
            ],
        )

        try:
            # The repository adds the document and its links, then flushes them
            # to obtain IDs and timestamps without committing the transaction.
            saved = self.repository.create(document)

            # Validate and copy the flushed document, generated IDs, timestamps,
            # and links into a Pydantic response before commit expires ORM data.
            # The response can then be used after the database session closes.
            response = PDFDocumentRead.model_validate(saved)

            # Commit the document and links together. Classify commit failures
            # using the same database-error rules as repository operations.
            try:
                self.repository.session.commit()
            except SQLAlchemyError as error:
                raise translate_database_error(error) from error
        except Exception:
            # Undo pending writes if persistence, response construction, or
            # commit fails, then let the caller handle the original failure.
            self.repository.session.rollback()
            raise

        return response

    # Look up a document by UUID and return its response schema, or None when
    # absent, so the router can decide how to represent a missing document.
    def get_document(self, document_id: UUID) -> PDFDocumentRead | None:
        # Fetch the document with its links already loaded for the nested response.
        document = self.repository.get_by_id(document_id)
        if document is None:
            return None

        # Copy the loaded values into a schema that remains usable after the
        # request's database session closes.
        return PDFDocumentRead.model_validate(document)
