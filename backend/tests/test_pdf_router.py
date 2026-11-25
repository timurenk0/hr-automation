from collections import Counter
from datetime import datetime, timezone
from io import BytesIO
import logging
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import UploadFile
from fastapi.exceptions import ResponseValidationError
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf.errors import PdfReadError
from starlette.datastructures import Headers, UploadFile as StarletteUploadFile

from pdf.exceptions import (
    PDFInvalidFilenameError, PDFEmptyUploadError, PDFUnsupportedMediaTypeError,
    PDFUploadTooLargeError, PDFInvalidError, PDFEncryptedError, PDFNotFoundError,
    PDFDatabaseUnavailableError, PDFPersistenceError,
)


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
    from main import app
    from pdf.dependencies import get_pdf_service
    from pdf.schemas import PDFDocumentRead, PDFLinkRead
    from pdf.service import PDFService

    response = PDFDocumentRead(
        id=uuid4(), filename="cv.pdf", identifier="cv.pdf", content="Developer",
        created_at=datetime.now(timezone.utc),
        links=[PDFLinkRead(
            id=uuid4(),
            platform="github",
            url="https://github.com/Alice",
        )],
    )
    service = Mock(spec=PDFService)
    service.create_document.return_value = response
    service.get_document.return_value = response
    service.list_documents.return_value = []
    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_pdf_service] = lambda: service
    uploads = []
    original_init = StarletteUploadFile.__init__

    def track_upload(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        uploads.append(self)

    monkeypatch.setattr(StarletteUploadFile, "__init__", track_upload)

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield SimpleNamespace(
                app=app, client=client, service=service, response=response, uploads=uploads,
            )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)


@pytest.mark.parametrize("content_type", [
    "application/pdf",
    "application/octet-stream",
    "binary/octet-stream",
    "application/pdf; version=1.7",
])
def test_upload_success(context, content_type):
    response = context.client.post(
        "/api/upload-pdf",
        files={"pdf": ("cv.pdf", b"pdf bytes", content_type)},
    )

    assert response.status_code == 201
    assert response.json() == context.response.model_dump(mode="json")
    context.service.create_document.assert_called_once_with("cv.pdf", b"pdf bytes")

    assert context.uploads and all(upload.file.closed for upload in context.uploads)


@pytest.mark.parametrize("filename, data, content_type, expected", [
    (" ", b"pdf", "application/pdf", 422),
    ("cv.pdf", b"", "application/pdf", 422),
    ("cv.pdf", b"pdf", "image/png", 415),
    ("cv.pdf", b"pdf", "text/plain", 415),
    ("cv.pdf", b"x" * (10 * 1024 * 1024 + 1), "application/pdf", 413),
], ids=["blank-filename", "empty-input", "image", "text", "too-large"])
def test_rejected_uploads_skip_service_and_close_files(
    context,
    filename,
    data,
    content_type,
    expected,
):
    response = context.client.post(
        "/api/upload-pdf",
        files={"pdf": (filename, data, content_type)},
    )

    assert response.status_code == expected
    assert set(response.json()["error"]) == {"code", "message", "details"}
    context.service.create_document.assert_not_called()

    assert context.uploads and all(upload.file.closed for upload in context.uploads)


def test_missing_file(context):
    assert context.client.post("/api/upload-pdf").status_code == 422
    context.service.create_document.assert_not_called()


def test_upload_at_limit_is_accepted(context):
    data = b"x" * (10 * 1024 * 1024)
    response = context.client.post(
        "/api/upload-pdf",
        files={"pdf": ("cv.pdf", data, "application/pdf")},
    )

    assert response.status_code == 201
    context.service.create_document.assert_called_once_with("cv.pdf", data)


@pytest.mark.parametrize("actual_size, reported_size, expected", [
    (10 * 1024 * 1024 + 100, 1, 413),
    (8, 999999999, 201),
])
def test_read_is_bounded_and_reported_size_is_ignored(
    context,
    actual_size,
    reported_size,
    expected,
):
    from pdf.router import MAX_UPLOAD_BYTES, upload_pdf

    class TrackedStream(BytesIO):
        def read(self, size: int | None = -1):
            self.requested_size = size

            return super().read(size)

    stream = TrackedStream(b"x" * actual_size)
    upload = UploadFile(
        file=stream, filename="cv.pdf", size=reported_size,
        headers=Headers({"content-type": "application/pdf"}),
    )
    if expected == 413:
        with pytest.raises(PDFUploadTooLargeError) as caught:
            upload_pdf(upload, context.service)

        context.service.create_document.assert_not_called()
    else:
        assert upload_pdf(upload, context.service) == context.response

    assert stream.requested_size == MAX_UPLOAD_BYTES + 1
    assert stream.closed


@pytest.mark.parametrize("encrypted", [False, True])
def test_malformed_and_encrypted_pdfs(context, make_pdf, encrypted):
    from pdf.parser import PDFParser

    def parse(filename, data):
        PDFParser(BytesIO(data)).parse()

    context.service.create_document.side_effect = parse
    data = make_pdf(encrypted=True) if encrypted else b"not a PDF"
    response = context.client.post(
        "/api/upload-pdf",
        files={"pdf": ("cv.pdf", data, "application/pdf")},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == ("PDF_ENCRYPTED" if encrypted else "PDF_INVALID")
    assert all(upload.file.closed for upload in context.uploads)


def test_successful_and_missing_lookup(context):
    document_id = context.response.id
    response = context.client.get(f"/api/pdf/{document_id}")

    assert response.status_code == 200
    assert response.json() == context.response.model_dump(mode="json")
    context.service.get_document.assert_called_once_with(document_id)
    context.service.get_document.return_value = None

    assert context.client.get(f"/api/pdf/{uuid4()}").status_code == 404


def test_invalid_uuid_and_collection_trailing_slash(context):
    assert context.client.get("/api/pdf/not-a-uuid").status_code == 422
    response = context.client.get("/api/pdf/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"].endswith("/api/pdf")
    assert context.client.get("/api/pdf/").json() == []
    context.service.get_document.assert_not_called()


def validation_error():
    from pdf.schemas import PDFDocumentRead

    try:
        PDFDocumentRead.model_validate({"id": "private-document-text"})
    except ValidationError as error:
        return error


@pytest.mark.parametrize("error_factory, expected, code", [
    (PDFInvalidFilenameError, 422, "PDF_INVALID_FILENAME"),
    (PDFEmptyUploadError, 422, "PDF_EMPTY_UPLOAD"),
    (PDFUnsupportedMediaTypeError, 415, "PDF_UNSUPPORTED_MEDIA_TYPE"),
    (PDFUploadTooLargeError, 413, "PDF_UPLOAD_TOO_LARGE"),
    (PDFInvalidError, 422, "PDF_INVALID"),
    (PDFEncryptedError, 422, "PDF_ENCRYPTED"),
    (PDFNotFoundError, 404, "PDF_NOT_FOUND"),
    (PDFDatabaseUnavailableError, 503, "PDF_DATABASE_UNAVAILABLE"),
    (PDFPersistenceError, 500, "PDF_PERSISTENCE_FAILED"),
    (lambda: ValueError("private-document-text"), 500, "INTERNAL_ERROR"),
    (lambda: PdfReadError("private-document-text"), 500, "INTERNAL_ERROR"),
    (validation_error, 500, "INTERNAL_ERROR"),
    (
        lambda: ResponseValidationError([{"input": "private-document-text"}]),
        500,
        "INTERNAL_ERROR",
    ),
    (lambda: RuntimeError("private-document-text"), 500, "INTERNAL_ERROR"),
])
@pytest.mark.parametrize("operation", ["upload", "lookup", "list"])
def test_safe_error_mapping(context, caplog, error_factory, expected, code, operation):
    with caplog.at_level(logging.ERROR, logger="core.exception_handlers"):
        if operation == "upload":
            context.service.create_document.side_effect = error_factory()
            response = context.client.post(
                "/api/upload-pdf",
                files={"pdf": ("cv.pdf", b"pdf", "application/pdf")},
            )

            assert all(upload.file.closed for upload in context.uploads)
        elif operation == "lookup":
            context.service.get_document.side_effect = error_factory()
            response = context.client.get(f"/api/pdf/{uuid4()}")
        else:
            context.service.list_documents.side_effect = error_factory()
            response = context.client.get("/api/pdf")

    assert response.status_code == expected
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["details"] == []

    for sensitive in (
        "private-document-text",
        "private-credential",
        "SELECT secret",
        "INSERT secret",
    ):
        assert sensitive not in response.text
        assert sensitive not in caplog.text
    if expected >= 500:
        assert "Request failed" in caplog.text
        assert all(
            record.exc_info is None
            for record in caplog.records
            if record.name == "core.exception_handlers"
        )


@pytest.mark.parametrize("operation", ["upload", "lookup", "list"])
def test_invalid_service_response_is_internal_failure(context, operation):
    if operation == "upload":
        context.service.create_document.return_value = {"id": "bad"}
        response = context.client.post(
            "/api/upload-pdf",
            files={"pdf": ("cv.pdf", b"pdf", "application/pdf")},
        )
    elif operation == "lookup":
        context.service.get_document.return_value = {"id": "bad"}
        response = context.client.get(f"/api/pdf/{uuid4()}")
    else:
        context.service.list_documents.return_value = [{"id": "bad"}]
        response = context.client.get("/api/pdf")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_registration_and_health(context):
    def endpoints(router):
        for route in router.routes:
            if hasattr(route, "original_router"):
                yield from endpoints(route.original_router)
            elif hasattr(route, "methods"):
                for method in route.methods:
                    yield method, route.path

    counts = Counter(endpoints(context.app))

    assert counts["POST", "/upload-pdf"] + counts["POST", "/api/upload-pdf"] == 1
    assert counts["GET", "/pdf/{document_id}"] + counts["GET", "/api/pdf/{document_id}"] == 1
    assert counts["GET", "/pdf"] + counts["GET", "/api/pdf"] == 1
    assert counts["GET", "/health"] + counts["GET", "/api/health"] == 1
    assert context.client.get("/api/health").json() == {"status": "OK"}
    assert set(context.app.openapi()["paths"]) >= {
        "/api/upload-pdf", "/api/pdf", "/api/pdf/{document_id}", "/api/health",
    }
    assert "/api/pdf-parsed" not in context.app.openapi()["paths"]
    assert context.client.get("/api/pdf-parsed").status_code == 404


def test_real_dependency_chain_uses_injected_session(context, monkeypatch):
    from core.database import get_db
    from pdf.dependencies import get_pdf_service
    from pdf.service import PDFService

    session = Mock()
    context.app.dependency_overrides.pop(get_pdf_service)
    context.app.dependency_overrides[get_db] = lambda: session

    def create(service, filename, data):
        assert service.repository.session is session

        return context.response

    monkeypatch.setattr(PDFService, "create_document", create)

    assert context.client.post(
        "/api/upload-pdf",
        files={"pdf": ("cv.pdf", b"pdf", "application/pdf")},
    ).status_code == 201
    session.commit.assert_not_called()
    session.close.assert_not_called()


@pytest.fixture
def persisted_context(context, tmp_path, request):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from core.database import Base, get_db
    from pdf.dependencies import get_pdf_service

    if getattr(request, "param", "sqlite") == "postgres":
        engine = request.getfixturevalue("migrated_postgres_engine")
    else:
        engine = create_engine(
            f"sqlite:///{tmp_path / 'uploads.db'}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(engine)

    def get_test_db():
        with Session(engine, autoflush=False) as session:
            yield session

    context.app.dependency_overrides.pop(get_pdf_service)
    context.app.dependency_overrides[get_db] = get_test_db

    try:
        yield context, engine
    finally:
        engine.dispose()


def test_upload_parses_once_and_returns_persisted_ids(persisted_context, make_pdf):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from pdf.models import PDFDocument, PDFLink
    from pdf.parser import PDFParser

    context, engine = persisted_context
    urls = ("HTTPS://GitHub.COM/Alice", "https://github.com/Alice",
            "https://www.linkedin.com/in/alice")

    with (
        patch("pdf.service.PDFParser", wraps=PDFParser) as parser,
        patch.object(PDFParser, "parse", autospec=True, side_effect=PDFParser.parse) as parse,
    ):
        response = context.client.post(
            "/api/upload-pdf",
            files={"pdf": ("cv.pdf", make_pdf(urls=urls), "application/pdf")},
        )

    assert response.status_code == 201
    parser.assert_called_once()
    parse.assert_called_once()
    payload = response.json()
    assert set(payload) == {"id", "filename", "identifier", "content", "created_at", "links"}
    assert [(link["platform"], link["url"]) for link in payload["links"]] == [
        ("github", urls[0]), ("linkedin", urls[2]),
    ]

    with Session(engine) as session:
        document = session.get(PDFDocument, UUID(payload["id"]))
        assert document is not None
        assert document.filename == "cv.pdf"
        assert document.content == payload["content"]
        links = list(session.scalars(select(PDFLink)))
        assert {str(link.id) for link in links} == {
            link["id"] for link in payload["links"]
        }
        assert len(links) == 2
        assert all(link.document_id == document.id for link in links)

    assert context.client.get(f"/api/pdf/{payload['id']}").json() == payload
    assert context.uploads and all(upload.file.closed for upload in context.uploads)


@pytest.mark.parametrize("persisted_context", ["sqlite", "postgres"], indirect=True)
def test_upload_preserves_distinct_hosts_and_persists_other_platforms(
    persisted_context, make_pdf,
):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from pdf.models import PDFLink
    from scraper.models import ScrapeResult

    context, engine = persisted_context
    urls = [
        "https://example.com/alice", "https://example.org/alice",
        "https://github.com/alice", "https://github.com.evil.org/alice",
        "https://www.linkedin.com/in/alice", "https://docs.python.org/alice",
        "https://fakegithub.com/alice", "http://localhost/alice",
        "http://127.0.0.1/alice", "https://[2001:db8::1]/alice",
        "https://b\u00fccher.example/alice", "https://github.com/topics/python",
    ]
    expected = [
        (url, "github" if index in {2, 11} else "linkedin" if index == 4 else "other")
        for index, url in enumerate(urls)
    ]
    with (
        patch("scraper.adapters.github_scraper.GithubScraper.execute",
              side_effect=AssertionError("Upload must not scrape GitHub")) as github,
        patch("scraper.adapters.apify.harvestapi_linkedin_scraper.HarvestApiLinkedInScraper.execute",
              side_effect=AssertionError("Upload must not scrape LinkedIn")) as linkedin,
    ):
        response = context.client.post(
            "/api/upload-pdf",
            files={"pdf": ("mixed.pdf", make_pdf(urls=[*urls, urls[0]]), "application/pdf")},
        )

    assert response.status_code == 201
    document = response.json()
    assert [(link["url"], link["platform"]) for link in document["links"]] == expected
    assert len({link["id"] for link in document["links"]}) == len(urls)
    with Session(engine) as session:
        saved = list(session.scalars(select(PDFLink)))
        assert {(link.url, link.platform) for link in saved} == set(expected)
        assert all(isinstance(link.platform, str) and link.platform for link in saved)
        assert {str(link.id) for link in saved} == {link["id"] for link in document["links"]}
        assert list(session.scalars(select(ScrapeResult))) == []

    fetched = context.client.get(f"/api/pdf/{document['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == document
    github.assert_not_called()
    linkedin.assert_not_called()


@pytest.mark.parametrize("persisted_context", ["sqlite", "postgres"], indirect=True)
def test_upload_persists_host_aliases_without_losing_scraper_eligible_links(
    persisted_context, make_pdf,
):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from pdf.models import PDFLink
    from scraper.url_classifier import classify_url

    context, engine = persisted_context
    urls = [
        "https://www.github.com/alice", "https://github.com/alice",
        "https://github.com./bob", "https://github.com/bob",
        "https://linkedin.com/in/alice", "https://www.linkedin.com/in/alice",
        "https://example.com/alice", "https://www.example.com/alice",
        "https://github.com:/charlie", "https://github.com/charlie",
        "https://ｇｉｔｈｕｂ.com/alice", "https://github.com/alice?ref=\\other",
    ]
    expected = [urls[index] for index in (0, 3, 4, 6, 7, 9)]

    response = context.client.post(
        "/api/upload-pdf",
        files={"pdf": ("aliases.pdf", make_pdf(urls=urls), "application/pdf")},
    )

    assert response.status_code == 201
    document = response.json()
    assert [link["url"] for link in document["links"]] == expected
    assert [classify_url(link["url"]) is not None for link in document["links"]] == [
        True, True, True, False, False, True,
    ]
    with Session(engine) as session:
        saved = list(session.scalars(select(PDFLink)))
        assert {link.url for link in saved} == set(expected)
        assert {str(link.id) for link in saved} == {link["id"] for link in document["links"]}

    assert context.client.get(f"/api/pdf/{document['id']}").json() == document


def test_list_returns_persisted_summaries_without_reparsing(
    persisted_context, make_pdf, monkeypatch,
):
    from pdf.schemas import PDFDocumentSummary

    context, _ = persisted_context
    assert context.client.get("/api/pdf").json() == []
    saved = context.client.post(
        "/api/upload-pdf",
        files={"pdf": ("cv.pdf", make_pdf(urls=("https://github.com/Alice",)),
                       "application/pdf")},
    ).json()
    monkeypatch.setattr(
        "pdf.service.PDFParser", Mock(side_effect=AssertionError("Unexpected parsing")),
    )

    response = context.client.get("/api/pdf")

    assert response.status_code == 200
    expected = {key: value for key, value in saved.items() if key != "content"}
    assert response.json() == [expected]
    assert context.client.get("/api/pdf").json() == [expected]
    assert PDFDocumentSummary.model_validate(expected).id == UUID(saved["id"])


def test_list_openapi_uses_dedicated_schema_without_content(context):
    schema = context.app.openapi()
    response_schema = schema["paths"]["/api/pdf"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]

    assert response_schema["type"] == "array"
    assert response_schema["items"]["$ref"].endswith("/PDFDocumentSummary")
    assert set(schema["components"]["schemas"]["PDFDocumentSummary"]["properties"]) == {
        "id", "filename", "identifier", "created_at", "links",
    }


@pytest.mark.parametrize("heading_size, second_size, expected", [
    (24, 12, "Zoë — Application"),
    (12, 12, "original file.pdf"),
    (24, 24, "original file.pdf"),
])
def test_identifier_upload_storage_list_detail_consistency(
    persisted_context, make_heading_pdf, monkeypatch, heading_size, second_size, expected,
):
    from sqlalchemy.orm import Session
    from pdf.models import PDFDocument

    context, engine = persisted_context
    data = make_heading_pdf([[('Zoë — Application', 30, 750, heading_size),
                              ('Other heading', 30, 700, second_size), ('Body', 30, 500, 12)]])
    response = context.client.post('/api/upload-pdf', files={
        'pdf': ('original file.pdf', data, 'application/pdf'),
    })
    assert response.status_code == 201
    saved = response.json()
    assert saved['identifier'] == expected
    assert saved['filename'] == 'original file.pdf'
    with Session(engine) as session:
        document = session.get(PDFDocument, UUID(saved['id']))
        assert document is not None and document.identifier == expected
        assert document.filename == saved['filename']

    monkeypatch.setattr('pdf.service.PDFParser', Mock(side_effect=AssertionError('Reads must not reparse')))
    summary = {key: value for key, value in saved.items() if key != 'content'}
    assert context.client.get('/api/pdf').json() == [summary]
    assert context.client.get(f"/api/pdf/{saved['id']}").json() == saved


@pytest.mark.parametrize("failure_point, expected_status, expected_code", [
    ("links", 500, "PDF_PERSISTENCE_FAILED"),
    ("commit", 500, "PDF_PERSISTENCE_FAILED"),
    ("unavailable", 503, "PDF_DATABASE_UNAVAILABLE"),
])
def test_upload_database_failure_rolls_back_document_and_links(
    persisted_context, make_pdf, monkeypatch,
    failure_point, expected_status, expected_code,
):
    from sqlalchemy import event, func, select
    from sqlalchemy.exc import IntegrityError, OperationalError
    from sqlalchemy.orm import Session

    from pdf.models import PDFDocument, PDFLink

    context, engine = persisted_context
    failure_type = OperationalError if failure_point == "unavailable" else IntegrityError
    failure = failure_type("INSERT", {}, Exception("private database error"))

    if failure_point == "links":
        def fail_link_insert(conn, cursor, statement, parameters, execution_context, many):
            if statement.startswith("INSERT INTO pdf_links"):
                raise failure

        event.listen(engine, "before_cursor_execute", fail_link_insert)
    else:
        monkeypatch.setattr(Session, "commit", Mock(side_effect=failure))

    response = context.client.post(
        "/api/upload-pdf",
        files={"pdf": ("cv.pdf", make_pdf(urls=("https://github.com/Alice",)),
                       "application/pdf")},
    )

    assert response.status_code == expected_status
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message", "details"}
    assert response.json()["error"]["code"] == expected_code
    assert response.json()["error"]["details"] == []
    assert "private database error" not in response.text

    with Session(engine) as session:
        for model in (PDFDocument, PDFLink):
            assert session.scalar(select(func.count()).select_from(model)) == 0

    assert context.uploads and all(upload.file.closed for upload in context.uploads)


def test_file_read_failure_propagates_and_upload_is_closed(context):
    from pdf.router import upload_pdf

    stream = Mock()
    stream.read.side_effect = OSError("private-document-text")
    upload = UploadFile(
        file=stream,
        filename="cv.pdf",
        headers=Headers({"content-type": "application/pdf"}),
    )

    with pytest.raises(OSError):
        upload_pdf(upload, context.service)

    stream.close.assert_called_once()
    context.service.create_document.assert_not_called()


def test_real_request_validation_details_are_safe(context):
    response = context.client.get("/api/pdf/private-document-text")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    assert response.json()["error"]["details"] == [{
        "location": ["path", "document_id"], "message": "Must be a valid UUID.",
    }]
    assert "private-document-text" not in response.text
    missing = context.client.post("/api/upload-pdf")

    assert missing.json()["error"]["details"] == [{
        "location": ["body", "pdf"], "message": "Field required.",
    }]


def test_openapi_documents_error_contract_and_all_pdf_codes(context):
    document = context.app.openapi()
    upload = document["paths"]["/api/upload-pdf"]["post"]["responses"]
    lookup = document["paths"]["/api/pdf/{document_id}"]["get"]["responses"]
    codes = set()

    for response in [*upload.values(), *lookup.values()]:
        content = response.get("content", {}).get("application/json", {})

        for example in content.get("examples", {}).values():
            codes.add(example["value"]["error"]["code"])

    assert codes == {
        "PDF_INVALID_FILENAME", "PDF_EMPTY_UPLOAD", "PDF_UNSUPPORTED_MEDIA_TYPE",
        "PDF_UPLOAD_TOO_LARGE", "PDF_INVALID", "PDF_ENCRYPTED", "PDF_NOT_FOUND",
        "PDF_DATABASE_UNAVAILABLE", "PDF_PERSISTENCE_FAILED", "INTERNAL_ERROR",
        "REQUEST_VALIDATION_FAILED",
    }
    schemas = document["components"]["schemas"]

    assert "error" in schemas["ErrorResponse"]["properties"]
    assert set(schemas["ErrorBody"]["properties"]) == {"code", "message", "details"}
    assert upload["422"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/ErrorResponse")
