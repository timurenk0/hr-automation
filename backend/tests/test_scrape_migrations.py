from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from core.database import Base
from pdf.models import PDFDocument, PDFLink
from scraper.repository import ScrapeResultRepository


BASELINE = "0001_pdf_baseline"
REVISION = "0002_scrape_results"


def config_for(connection=None):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    if connection is not None:
        config.attributes["connection"] = connection

    return config


def test_scrape_revision_depends_on_pdf_baseline():
    revision = ScriptDirectory.from_config(config_for()).get_revision(REVISION)

    assert revision is not None
    assert revision.down_revision == BASELINE


def test_upgrade_and_downgrade_preserve_existing_pdf_rows(postgres_engine):
    with postgres_engine.begin() as connection:
        command.upgrade(config_for(connection), BASELINE)
    document_id, link_id = uuid4(), uuid4()
    with Session(postgres_engine) as session:
        # Insert only columns available at the historical revision.
        documents = sa.Table("pdf_documents", sa.MetaData(), autoload_with=session.connection())
        session.execute(documents.insert(), {
            "id": document_id, "filename": "existing.pdf", "content": "Preserved document text",
        })
        session.add(PDFLink(id=link_id, document_id=document_id, platform="github",
                            url="https://github.com/alice"))
        session.commit()

    with postgres_engine.begin() as connection:
        config = config_for(connection)
        command.upgrade(config, REVISION)
        inspector = sa.inspect(connection)
        columns = {column["name"]: column for column in inspector.get_columns("scrape_results")}
        assert set(columns) == {
            "link_id", "provider", "status", "data", "error_code", "attempted_at", "scraped_at",
        }
        assert isinstance(columns["data"]["type"], JSONB)
        assert isinstance(columns["link_id"]["type"], sa.Uuid)
        assert columns["status"]["type"].length == 20
        assert columns["provider"]["type"].length == 50
        assert columns["error_code"]["type"].length == 100
        assert columns["attempted_at"]["type"].timezone is True
        assert columns["scraped_at"]["type"].timezone is True
        assert columns["attempted_at"]["default"] == "now()"
        assert {name for name, column in columns.items() if not column["nullable"]} == {
            "link_id", "status", "attempted_at",
        }
        assert inspector.get_pk_constraint("scrape_results")["constrained_columns"] == ["link_id"]
        assert inspector.get_indexes("scrape_results") == []
        foreign_key = inspector.get_foreign_keys("scrape_results")[0]
        assert foreign_key["constrained_columns"] == ["link_id"]
        assert foreign_key["referred_table"] == "pdf_links"
        assert foreign_key["referred_columns"] == ["id"]
        assert foreign_key["options"]["ondelete"] == "CASCADE"
        assert inspector.get_check_constraints("scrape_results")[0]["name"] == "ck_scrape_results_status"
        command.upgrade(config, "head")
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": True},
        )
        assert compare_metadata(context, Base.metadata) == []
        command.check(config)

    with Session(postgres_engine) as session:
        assert session.get(PDFLink, link_id) is not None
        ScrapeResultRepository(session).upsert_result(
            link_id, provider="github", status="succeeded", data={"profile": {}},
        )
        session.commit()

    with postgres_engine.begin() as connection:
        command.downgrade(config_for(connection), BASELINE)
        assert set(sa.inspect(connection).get_table_names()) == {
            "pdf_documents", "pdf_links", "alembic_version",
        }
        assert MigrationContext.configure(connection).get_current_revision() == BASELINE

    with Session(postgres_engine) as session:
        document = session.execute(sa.select(
            PDFDocument.filename, PDFDocument.content,
        ).where(PDFDocument.id == document_id)).one_or_none()
        assert document is not None
        assert document.filename == "existing.pdf"
        assert document.content == "Preserved document text"
        assert list(session.scalars(sa.select(PDFLink.id).where(
            PDFLink.document_id == document_id,
        ))) == [link_id]

    with postgres_engine.begin() as connection:
        command.upgrade(config_for(connection), "head")
        command.check(config_for(connection))
