from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pdf.models import PDFDocument


PREVIOUS = "0005_pdf_full_name"
REVISION = "0006_pdf_identifier"


def config_for(connection=None):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def test_identifier_is_the_only_head_and_follows_full_name():
    scripts = ScriptDirectory.from_config(config_for())
    revision = scripts.get_revision(REVISION)
    assert revision is not None and revision.down_revision == PREVIOUS
    assert scripts.get_heads() == [REVISION]


def test_upgrade_preserves_values_backfills_blanks_and_round_trips(postgres_engine):
    samples = [
        ("Original heading", "original.pdf"),
        ("  Zoë — Résumé  ", "unicode.pdf"),
        (None, "  original filename.pdf  "),
        ("\t\n\u00a0", "legacy.pdf"),
        ("", ""),
        (None, "\t\u3000"),
        ("Saved heading", ""),
    ]
    with postgres_engine.begin() as connection:
        config = config_for(connection)
        command.upgrade(config, PREVIOUS)
        old = sa.Table("pdf_documents", sa.MetaData(), autoload_with=connection)
        links = sa.Table("pdf_links", sa.MetaData(), autoload_with=connection)
        expected = {}
        for full_name, filename in samples:
            document_id = uuid4()
            connection.execute(old.insert().values(
                id=document_id, filename=filename, full_name=full_name, content="Preserved content",
            ))
            expected[document_id] = full_name if full_name and full_name.strip() else (
                filename if filename.strip() else f"Document {document_id}"
            )
        first_id = next(iter(expected))
        connection.execute(links.insert().values(
            id=uuid4(), document_id=first_id, platform="github", url="https://github.com/example",
        ))
        original_data = {
            row.id: (row.filename, row.content, row.created_at)
            for row in connection.execute(old.select())
        }
        original_links = connection.execute(links.select()).all()
        original_tables = set(sa.inspect(connection).get_table_names())

        command.upgrade(config, REVISION)
        columns = {column["name"]: column for column in sa.inspect(connection).get_columns("pdf_documents")}
        assert "full_name" not in columns
        assert isinstance(columns["identifier"]["type"], sa.Text)
        assert columns["identifier"]["nullable"] is False
        assert columns["identifier"]["default"] is None
        current = sa.Table("pdf_documents", sa.MetaData(), autoload_with=connection)
        assert {row.id: row.identifier for row in connection.execute(current.select())} == expected
        assert {
            row.id: (row.filename, row.content, row.created_at)
            for row in connection.execute(current.select())
        } == original_data
        assert set(sa.inspect(connection).get_table_names()) == original_tables
        assert connection.execute(links.select()).all() == original_links
        command.check(config)

        for values in ({}, {"identifier": None}):
            with pytest.raises(IntegrityError):
                with connection.begin_nested():
                    connection.execute(current.insert().values(
                        id=uuid4(), filename="new.pdf", content="", **values,
                    ))

        command.downgrade(config, PREVIOUS)
        columns = {column["name"]: column for column in sa.inspect(connection).get_columns("pdf_documents")}
        assert "identifier" not in columns
        assert columns["full_name"]["nullable"] is True
        assert {row.id: row.full_name for row in connection.execute(old.select())} == expected
        assert connection.execute(links.select()).all() == original_links
        command.upgrade(config, REVISION)
        command.check(config)
        assert {row.id: row.identifier for row in connection.execute(current.select())} == expected

    with Session(postgres_engine) as session:
        for document_id, identifier in expected.items():
            saved = session.get(PDFDocument, document_id)
            assert saved is not None and saved.identifier == identifier
