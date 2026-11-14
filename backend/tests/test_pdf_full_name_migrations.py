from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from pdf.models import PDFDocument


PREVIOUS = "0004_document_evaluations"
REVISION = "0005_pdf_full_name"


def config_for(connection=None):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def test_full_name_revision_follows_evaluations_and_is_the_only_head():
    scripts = ScriptDirectory.from_config(config_for())
    revision = scripts.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == PREVIOUS
    assert scripts.get_heads() == [REVISION]


def test_full_name_upgrade_downgrade_preserves_existing_documents_and_links(postgres_engine):
    document_id, link_id = uuid4(), uuid4()
    with postgres_engine.begin() as connection:
        config = config_for(connection)
        command.upgrade(config, PREVIOUS)
        metadata = sa.MetaData()
        documents = sa.Table("pdf_documents", metadata, autoload_with=connection)
        links = sa.Table("pdf_links", metadata, autoload_with=connection)
        connection.execute(documents.insert(), {
            "id": document_id, "filename": "existing.pdf", "content": "Existing text",
        })
        connection.execute(links.insert(), {
            "id": link_id, "document_id": document_id,
            "platform": "github", "url": "https://github.com/alice",
        })
        original_document = connection.execute(documents.select()).mappings().one()
        original_link = connection.execute(links.select()).mappings().one()
        original_tables = set(sa.inspect(connection).get_table_names())

        command.upgrade(config, REVISION)
        columns = {column["name"]: column for column in sa.inspect(connection).get_columns("pdf_documents")}
        assert set(columns) == set(documents.c.keys()) | {"full_name"}
        assert isinstance(columns["full_name"]["type"], sa.Text)
        assert columns["full_name"]["nullable"] is True
        assert columns["full_name"]["default"] is None
        assert connection.scalar(sa.select(PDFDocument.full_name).where(
            PDFDocument.id == document_id,
        )) is None
        assert connection.execute(documents.select()).mappings().one() == original_document
        assert connection.execute(links.select()).mappings().one() == original_link
        command.check(config)

        # A populated name must not prevent rollback of this revision.
        connection.execute(sa.update(PDFDocument.__table__).where(
            PDFDocument.id == document_id,
        ).values(full_name="Alice Example"))
        command.downgrade(config, PREVIOUS)
        assert MigrationContext.configure(connection).get_current_revision() == PREVIOUS
        assert set(sa.inspect(connection).get_table_names()) == original_tables
        assert {column["name"] for column in sa.inspect(connection).get_columns("pdf_documents")} == set(documents.c.keys())
        assert connection.execute(documents.select()).mappings().one() == original_document
        assert connection.execute(links.select()).mappings().one() == original_link

        command.upgrade(config, REVISION)
        command.check(config)

    with Session(postgres_engine) as session:
        document = session.get(PDFDocument, document_id)
        assert document is not None
        assert document.full_name is None
        assert document.filename == original_document["filename"]
        assert document.content == original_document["content"]
        assert document.created_at == original_document["created_at"]
        assert [link.id for link in document.links] == [link_id]


@pytest.mark.parametrize("values", [{}, {"full_name": None}, {"full_name": "Zoë O’Neill-Łukasz"}],
                         ids=["omitted", "explicit-null", "unicode-name"])
def test_full_name_orm_round_trip(migrated_postgres_engine, values):
    with Session(migrated_postgres_engine) as session:
        document = PDFDocument(filename="cv.pdf", content="Saved text", **values)
        session.add(document)
        session.flush()
        document_id = document.id
        session.commit()

    with Session(migrated_postgres_engine) as session:
        saved = session.get(PDFDocument, document_id)
        assert saved is not None
        assert saved.full_name == values.get("full_name")
