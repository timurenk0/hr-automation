from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID, uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.database import Base, get_db
from pdf.models import PDFDocument, PDFLink


BACKEND = Path(__file__).resolve().parents[1]
BASELINE = "0001_pdf_baseline"
HEAD = "0006_pdf_identifier"


def migration_config(connection) -> Config:
    config = Config(str(BACKEND / "alembic.ini"), stdout=StringIO())
    config.attributes["connection"] = connection

    return config


def test_offline_baseline_uses_configuration_without_application_side_effects(tmp_path):
    script = """
from io import StringIO
import sys
from unittest.mock import patch
from alembic import command
from alembic.config import Config

output = StringIO()
config = Config(sys.argv[1], output_buffer=output)
with (
    patch('sqlalchemy.create_engine', side_effect=AssertionError('Unexpected engine')),
    patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')),
):
    command.upgrade(config, 'head', sql=True)

sql = output.getvalue()
assert 'CREATE TABLE pdf_documents' in sql
assert 'CREATE TABLE pdf_links' in sql
assert 'CREATE TABLE scrape_results' in sql
assert 'CREATE TABLE document_ai_analyses' in sql
assert 'CREATE TABLE document_evaluations' in sql
assert 'ALTER TABLE pdf_documents ADD COLUMN full_name TEXT' in sql
assert 'RENAME full_name TO identifier' in sql
assert 'ALTER COLUMN identifier SET NOT NULL' in sql
assert 'JSONB' in sql
assert 'ck_scrape_results_status' in sql
assert 'TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL' in sql
assert 'ON DELETE CASCADE' in sql
assert 'uq_pdf_links_source' in sql
assert 'ix_pdf_links_document_id' in sql
assert 'UUID NOT NULL' in sql
assert 'main' not in sys.modules
assert 'pdf.parser' not in sys.modules
assert 'scraper.service' not in sys.modules
assert not any(name.startswith('scraper.adapters') for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(BACKEND / "alembic.ini")],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(BACKEND), "APIFY_TOKEN": "",
             "DATABASE_URL": "postgresql+psycopg://test-only:test-only@invalid/test"},
        capture_output=True, text=True, timeout=20,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_postgres_head_matches_models_and_round_trips(postgres_engine):
    with postgres_engine.begin() as connection:
        config = migration_config(connection)
        command.upgrade(config, "head")
        inspector = sa.inspect(connection)

        assert set(inspector.get_table_names()) == {
            "pdf_documents", "pdf_links", "scrape_results", "document_ai_analyses",
            "document_evaluations", "alembic_version",
        }
        for table in ("pdf_documents", "pdf_links"):
            columns = inspector.get_columns(table)
            assert all(not column["nullable"] for column in columns)
            assert inspector.get_pk_constraint(table)["constrained_columns"] == ["id"]
            for column in columns:
                if column["name"] in {"id", "document_id"}:
                    assert isinstance(column["type"], sa.Uuid)
                if column["name"] != "created_at":
                    assert column["default"] is None

        assert inspector.get_foreign_keys("pdf_links")[0]["options"]["ondelete"] == "CASCADE"
        assert inspector.get_unique_constraints("pdf_links")[0]["name"] == "uq_pdf_links_source"
        assert any(
            index["name"] == "ix_pdf_links_document_id"
            and index["column_names"] == ["document_id"] and not index["unique"]
            for index in inspector.get_indexes("pdf_links")
        )
        migration_context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": True},
        )
        assert compare_metadata(migration_context, Base.metadata) == []
        command.check(config)
        command.downgrade(config, "base")
        assert set(sa.inspect(connection).get_table_names()) == {"alembic_version"}
        command.upgrade(config, "head")
        command.check(config)


def test_postgres_cli_uses_application_configuration(postgres_engine, tmp_path):
    with postgres_engine.connect() as connection:
        schema = connection.scalar(sa.text("SELECT current_schema()"))
    url = postgres_engine.url.update_query_dict({"options": f"-csearch_path={schema}"})
    environment = {
        **os.environ, "APIFY_TOKEN": "",
        "DATABASE_URL": url.render_as_string(hide_password=False),
    }

    for arguments in (("upgrade", "head"), ("current",), ("check",)):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(BACKEND / "alembic.ini"),
             *arguments],
            cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr

    with postgres_engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision() == HEAD


def test_existing_equivalent_postgres_schema_can_be_stamped_without_data_loss(
    postgres_engine,
):
    # Build the unstamped historical schema, not today's ORM schema.
    baseline = ScriptDirectory.from_config(migration_config(None)).get_revision(BASELINE)
    assert baseline is not None
    with postgres_engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            baseline.module.upgrade()
    document_id, link_id = uuid4(), uuid4()
    with Session(postgres_engine) as session:
        documents = sa.Table("pdf_documents", sa.MetaData(), autoload_with=session.connection())
        session.execute(documents.insert(), {
            "id": document_id, "filename": "existing.pdf", "content": "Existing text",
        })
        session.add(PDFLink(id=link_id, document_id=document_id, platform="github",
                            url="https://github.com/alice"))
        session.commit()

    with postgres_engine.begin() as connection:
        context = MigrationContext.configure(
            connection, opts={
                "compare_type": True, "compare_server_default": True,
                "include_object": lambda obj, name, type_, reflected, compare_to:
                    (type_ != "table" or name in {"pdf_documents", "pdf_links"})
                    and not (type_ == "column" and name == "identifier"),
            },
        )
        assert compare_metadata(context, Base.metadata) == []
        config = migration_config(connection)
        command.stamp(config, BASELINE)
        command.upgrade(config, "head")
        command.check(config)
        assert MigrationContext.configure(connection).get_current_revision() == HEAD

    with Session(postgres_engine) as session:
        document = session.get(PDFDocument, document_id)
        assert document is not None
        assert document.content == "Existing text"
        assert [link.id for link in document.links] == [link_id]


def test_migrated_postgres_supports_upload_listing_constraints_and_cascade(
    postgres_engine, make_pdf,
):
    from main import app

    with postgres_engine.begin() as connection:
        command.upgrade(migration_config(connection), "head")

    def get_test_db():
        with Session(postgres_engine, autoflush=False) as session:
            yield session

    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = get_test_db

    try:
        with TestClient(app) as client:
            assert client.get("/api/pdf").json() == []
            response = client.post(
                "/api/upload-pdf",
                files={"pdf": ("cv.pdf", make_pdf(urls=("https://github.com/alice",)),
                               "application/pdf")},
            )
            assert response.status_code == 201
            saved = response.json()
            summary = {key: value for key, value in saved.items() if key != "content"}
            assert client.get("/api/pdf").json() == [summary]
            assert client.get(f"/api/pdf/{saved['id']}").json() == saved
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)

    with postgres_engine.begin() as connection:
        for document_id in (UUID(saved["id"]), uuid4()):
            with pytest.raises(IntegrityError):
                with connection.begin_nested():
                    connection.execute(sa.insert(PDFLink), {
                        "id": uuid4(), "document_id": document_id,
                        "platform": "github", "url": "https://github.com/alice",
                    })

        connection.execute(sa.delete(PDFDocument).where(PDFDocument.id == UUID(saved["id"])))
        assert connection.scalar(sa.select(sa.func.count()).select_from(PDFLink)) == 0


def test_unmapped_legacy_ai_column_is_preserved_during_pdf_operations(postgres_engine, make_pdf):
    from sqlalchemy.dialects.postgresql import JSONB

    from pdf.repository import PDFRepository
    from pdf.service import PDFService

    document_id = uuid4()
    existing_analysis = {"identity": {"name": "Alice"}, "legacy": {"keep": True}}
    with postgres_engine.begin() as connection:
        command.upgrade(migration_config(connection), "head")
        # Simulate a manually added column in a disposable database. Application
        # reads and uploads must not require, remove, or overwrite its payload.
        Operations(MigrationContext.configure(connection)).add_column(
            "pdf_documents", sa.Column("ai_analysis", JSONB, nullable=True),
        )
        documents = sa.Table("pdf_documents", sa.MetaData(), autoload_with=connection)
        connection.execute(documents.insert().values(
            id=document_id, filename="existing.pdf", identifier="existing.pdf", content="Alice",
            ai_analysis=existing_analysis,
        ))

    assert "ai_analysis" not in PDFDocument.__table__.columns
    with Session(postgres_engine) as session:
        service = PDFService(PDFRepository(session))
        saved = service.get_document(document_id)
        assert saved is not None
        assert saved.content == "Alice"
        service.create_document("new.pdf", make_pdf())
        assert len(service.list_documents()) == 2

    with postgres_engine.connect() as connection:
        assert connection.scalar(sa.select(documents.c.ai_analysis).where(
            documents.c.id == document_id,
        )) == existing_analysis
