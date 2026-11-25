from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pdf.exceptions import PDFPersistenceError


@pytest.fixture
def session(monkeypatch):
    # Model imports initialize the application engine; no Postgres connection
    # is opened. Repository operations below use only the isolated test engine.
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
    from core.database import Base
    from pdf.models import PDFDocument, PDFLink

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    try:
        with Session(engine, autoflush=False) as session:
            yield session
    finally:
        engine.dispose()


def test_create_flushes_document_and_links_but_allows_rollback(session):
    from pdf.models import PDFDocument, PDFLink
    from pdf.repository import PDFRepository

    repository = PDFRepository(session)
    document = PDFDocument(
        filename="cv.pdf", identifier="cv.pdf", content="Developer",
        links=[PDFLink(platform="github", url="https://github.com/example")],
    )

    saved = repository.create(document)
    document_id = saved.id

    assert saved.created_at is not None
    assert saved.links[0].id is not None
    assert saved.links[0].document_id == document_id

    session.rollback()

    assert repository.get_by_id(document_id) is None
    assert repository.get_links_by_document_id(document_id) == []


def test_read_loads_nested_links_for_serialization_after_session_closes(session):
    from pdf.models import PDFDocument, PDFLink
    from pdf.repository import PDFRepository
    from pdf.schemas import PDFDocumentRead

    repository = PDFRepository(session)
    document = repository.create(PDFDocument(
        filename="cv.pdf", identifier="cv.pdf", content="Developer",
        links=[PDFLink(platform="github", url="https://github.com/example")],
    ))
    document_id = document.id
    session.commit()
    session.expunge_all()

    fetched = repository.get_by_id(document_id)
    session.close()

    response = PDFDocumentRead.model_validate(fetched)

    assert response.id == document_id
    assert response.links[0].url == "https://github.com/example"


def test_link_queries_are_scoped_to_the_document(session):
    from pdf.models import PDFDocument, PDFLink
    from pdf.repository import PDFRepository

    repository = PDFRepository(session)
    first = repository.create(PDFDocument(
        filename="first.pdf", identifier="first.pdf", content="",
        links=[PDFLink(platform="github", url="https://github.com/first")],
    ))
    repository.create(PDFDocument(
        filename="second.pdf", identifier="second.pdf", content="",
        links=[PDFLink(platform="github", url="https://github.com/second")],
    ))
    empty = repository.create(PDFDocument(filename="empty.pdf", identifier="empty.pdf", content="", links=[]))

    links = repository.get_links_by_document_id(first.id)

    assert [link.url for link in links] == ["https://github.com/first"]
    empty_document = repository.get_by_id(empty.id)
    assert empty_document is not None and empty_document.links == []
    assert repository.get_links_by_document_id(empty.id) == []
    assert repository.get_by_id(uuid4()) is None
    assert repository.get_links_by_document_id(uuid4()) == []


def test_duplicate_link_failure_can_be_rolled_back_by_the_caller(session):
    from pdf.models import PDFDocument, PDFLink
    from pdf.repository import PDFRepository

    repository = PDFRepository(session)
    document = PDFDocument(
        filename="cv.pdf", identifier="cv.pdf", content="",
        links=[
            PDFLink(platform="github", url="https://github.com/example"),
            PDFLink(platform="github", url="https://github.com/example"),
        ],
    )

    with pytest.raises(PDFPersistenceError) as caught:
        repository.create(document)

    assert isinstance(caught.value.__cause__, IntegrityError)
    session.rollback()

    assert repository.get_by_id(document.id) is None
    assert repository.get_links_by_document_id(document.id) == []


def test_list_orders_documents_loads_links_in_batches_and_omits_text(session):
    from datetime import datetime, timedelta, timezone
    from uuid import UUID

    from sqlalchemy import event, inspect

    from pdf.models import PDFDocument, PDFLink
    from pdf.repository import PDFRepository
    from pdf.schemas import PDFDocumentSummary

    now = datetime.now(timezone.utc)
    for number in range(1, 5):
        session.add(PDFDocument(
            id=UUID(int=number), filename=f"cv-{number}.pdf", identifier=f"cv-{number}.pdf", content="private text",
            created_at=now if number < 4 else now - timedelta(days=1),
            links=[] if number == 2 else [
                PDFLink(platform="github", url=f"https://github.com/user{number}")
            ],
        ))
    session.commit()
    session.expunge_all()
    statements = []

    def record_query(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", record_query)
    try:
        documents = PDFRepository(session).list_documents()
        assert all("content" in inspect(document).unloaded for document in documents)
        session.close()
        summaries = [PDFDocumentSummary.model_validate(document) for document in documents]
    finally:
        event.remove(engine, "before_cursor_execute", record_query)

    assert [document.id.int for document in summaries] == [3, 2, 1, 4]
    assert [document.identifier for document in summaries] == ["cv-3.pdf", "cv-2.pdf", "cv-1.pdf", "cv-4.pdf"]
    assert summaries[1].links == []
    assert summaries[0].links[0].platform == "github"
    assert len(statements) == 2
    assert all("pdf_documents.content" not in statement for statement in statements)
    assert all("content" not in document.model_dump() for document in summaries)


def test_list_empty_database(session):
    from pdf.repository import PDFRepository

    assert PDFRepository(session).list_documents() == []


@pytest.mark.parametrize("unavailable", [False, True])
def test_list_translates_database_errors_without_committing(unavailable):
    from unittest.mock import Mock

    from sqlalchemy.exc import OperationalError

    from pdf.exceptions import PDFDatabaseUnavailableError
    from pdf.repository import PDFRepository

    session = Mock(spec=Session)
    kind = OperationalError if unavailable else IntegrityError
    failure = kind("SELECT private query", {}, Exception("private database error"))
    session.scalars.side_effect = failure

    with pytest.raises(
        PDFDatabaseUnavailableError if unavailable else PDFPersistenceError
    ) as caught:
        PDFRepository(session).list_documents()

    assert caught.value.__cause__ is failure
    session.commit.assert_not_called()
