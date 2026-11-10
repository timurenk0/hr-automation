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

from ai.repository import DocumentAIAnalysisRepository
from ai.output_schemas import CandidateIdentity, CVAnalysis
from core.database import Base
from pdf.models import PDFDocument, PDFLink
from scraper.models import ScrapeResult
from scraper.repository import ScrapeResultRepository


PREVIOUS = "0002_scrape_results"
REVISION = "0003_document_ai_analyses"


def config_for(connection=None):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    if connection is not None:
        config.attributes["connection"] = connection

    return config


def test_analysis_revision_follows_scraping_revision():
    revision = ScriptDirectory.from_config(config_for()).get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == PREVIOUS
    assert ScriptDirectory.from_config(config_for()).get_current_head() == "0004_document_evaluations"


def test_analysis_upgrade_and_downgrade_preserve_pdf_and_scraping_data(postgres_engine):
    with postgres_engine.begin() as connection:
        command.upgrade(config_for(connection), PREVIOUS)
    document_id, link_id = uuid4(), uuid4()
    with Session(postgres_engine) as session:
        session.add(PDFDocument(
            id=document_id, filename="existing.pdf", content="Alice",
            links=[PDFLink(id=link_id, platform="github", url="https://github.com/alice")],
        ))
        session.flush()
        ScrapeResultRepository(session).upsert_result(
            link_id, provider="github", status="succeeded", data={"profile": {"name": "Alice"}},
        )
        session.commit()

    with postgres_engine.begin() as connection:
        config = config_for(connection)
        command.upgrade(config, REVISION)
        inspector = sa.inspect(connection)
        assert set(inspector.get_table_names()) == {
            "pdf_documents", "pdf_links", "scrape_results", "document_ai_analyses", "alembic_version",
        }
        columns = {column["name"]: column for column in inspector.get_columns("document_ai_analyses")}
        assert set(columns) == {
            "id", "document_id", "result", "source_hash", "model_name",
            "prompt_version", "schema_version", "created_at",
        }
        assert all(not column["nullable"] for column in columns.values())
        assert isinstance(columns["id"]["type"], sa.Uuid)
        assert isinstance(columns["document_id"]["type"], sa.Uuid)
        assert isinstance(columns["result"]["type"], JSONB)
        assert columns["source_hash"]["type"].length == 64
        assert columns["model_name"]["type"].length == 255
        assert columns["prompt_version"]["type"].length == 50
        assert columns["schema_version"]["type"].length == 50
        assert columns["created_at"]["type"].timezone is True
        assert columns["created_at"]["default"] == "now()"
        assert all(column["default"] is None for name, column in columns.items() if name != "created_at")
        assert inspector.get_pk_constraint("document_ai_analyses")["constrained_columns"] == ["id"]
        fk = inspector.get_foreign_keys("document_ai_analyses")[0]
        assert fk["constrained_columns"] == ["document_id"]
        assert fk["referred_table"] == "pdf_documents"
        assert fk["referred_columns"] == ["id"]
        assert fk["options"]["ondelete"] == "CASCADE"
        indexes = {index["name"]: index for index in inspector.get_indexes("document_ai_analyses")}
        assert set(indexes) == {"ix_document_ai_analyses_latest", "ix_document_ai_analyses_cache"}
        assert indexes["ix_document_ai_analyses_latest"]["column_names"] == ["document_id", "created_at", "id"]
        assert indexes["ix_document_ai_analyses_cache"]["column_names"] == [
            "document_id", "source_hash", "model_name", "prompt_version", "schema_version", "created_at", "id",
        ]
        assert all(not index["unique"] for index in indexes.values())
        assert "ai_analysis" not in {column["name"] for column in inspector.get_columns("pdf_documents")}
        # Inspect the original revision above, then compare all models at head.
        command.upgrade(config, "head")
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": True},
        )
        assert compare_metadata(context, Base.metadata) == []
        command.check(config)

    with Session(postgres_engine) as session:
        row = DocumentAIAnalysisRepository(session).create(
            document_id, analysis=CVAnalysis(identity=CandidateIdentity(name="Alice")),
            analyzed_text="Alice", model_name="test-model", prompt_version="1", schema_version="1",
        )
        assert row.id is not None
        session.commit()

    with postgres_engine.begin() as connection:
        command.downgrade(config_for(connection), PREVIOUS)
        assert set(sa.inspect(connection).get_table_names()) == {
            "pdf_documents", "pdf_links", "scrape_results", "alembic_version",
        }
        assert MigrationContext.configure(connection).get_current_revision() == PREVIOUS
    with Session(postgres_engine) as session:
        document = session.get(PDFDocument, document_id)
        assert document is not None and document.content == "Alice"
        assert [link.id for link in document.links] == [link_id]
        result = session.get(ScrapeResult, link_id)
        assert result is not None and result.data == {"profile": {"name": "Alice"}}
    with postgres_engine.begin() as connection:
        command.upgrade(config_for(connection), "head")
        command.check(config_for(connection))
