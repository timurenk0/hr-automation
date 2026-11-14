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

from ai.models import DocumentAIAnalysis
from ai.repository import hash_source_text
from core.database import Base
from pdf.models import PDFDocument, PDFLink
from scraper.models import ScrapeResult
from scraper.repository import ScrapeResultRepository


PREVIOUS = "0003_document_ai_analyses"
REVISION = "0004_document_evaluations"


def config_for(connection=None):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def test_evaluation_migration_is_the_next_revision():
    scripts = ScriptDirectory.from_config(config_for())
    revision = scripts.get_revision(REVISION)
    assert revision is not None and revision.down_revision == PREVIOUS


def test_evaluation_upgrade_downgrade_and_older_data_preservation(postgres_engine):
    with postgres_engine.begin() as connection:
        command.upgrade(config_for(connection), PREVIOUS)
    document_id, link_id = uuid4(), uuid4()
    with Session(postgres_engine) as session:
        # Insert only columns available at the historical revision.
        documents = sa.Table("pdf_documents", sa.MetaData(), autoload_with=session.connection())
        session.execute(documents.insert(), {
            "id": document_id, "filename": "existing.pdf", "content": "Python",
        })
        session.add(PDFLink(id=link_id, document_id=document_id, platform="github",
                            url="https://github.com/alice"))
        session.flush()
        ScrapeResultRepository(session).upsert_result(
            link_id, provider="github", status="succeeded", data={"profile": {"language": "Python"}},
        )
        analysis = DocumentAIAnalysis(
            document_id=document_id, result={"identity": {"name": "Alice"}},
            source_hash=hash_source_text("Python"), model_name="test", prompt_version="1", schema_version="1",
        )
        session.add(analysis)
        session.flush()
        analysis_id = analysis.id
        session.commit()

    with postgres_engine.begin() as connection:
        command.upgrade(config_for(connection), REVISION)
        inspector = sa.inspect(connection)
        columns = {column["name"]: column for column in inspector.get_columns("document_evaluations")}
        assert set(columns) == {
            "id", "document_id", "job_description", "job_description_hash", "context_hash",
            "candidate_context", "result", "model_name", "prompt_version", "schema_version", "created_at",
        }
        assert all(not column["nullable"] for column in columns.values())
        assert isinstance(columns["id"]["type"], sa.Uuid)
        assert isinstance(columns["document_id"]["type"], sa.Uuid)
        assert isinstance(columns["job_description"]["type"], sa.Text)
        assert isinstance(columns["candidate_context"]["type"], JSONB)
        assert isinstance(columns["result"]["type"], JSONB)
        assert columns["created_at"]["type"].timezone is True
        assert columns["created_at"]["default"] == "now()"
        for name, length in [("job_description_hash", 64), ("context_hash", 64),
                             ("model_name", 255), ("prompt_version", 50), ("schema_version", 50)]:
            assert columns[name]["type"].length == length
        fk = inspector.get_foreign_keys("document_evaluations")[0]
        assert fk["constrained_columns"] == ["document_id"]
        assert fk["referred_table"] == "pdf_documents"
        assert fk["options"]["ondelete"] == "CASCADE"
        assert inspector.get_pk_constraint("document_evaluations")["constrained_columns"] == ["id"]
        indexes = {index["name"]: index for index in inspector.get_indexes("document_evaluations")}
        assert indexes["ix_document_evaluations_latest"]["column_names"] == ["document_id", "created_at", "id"]
        assert indexes["ix_document_evaluations_cache"]["column_names"] == [
            "document_id", "job_description_hash", "context_hash", "model_name",
            "prompt_version", "schema_version", "created_at", "id",
        ]
        assert all(not index["unique"] for index in indexes.values())
        # Compare today's models only after applying all subsequent revisions.
        command.upgrade(config_for(connection), "head")
        migration = MigrationContext.configure(connection, opts={"compare_type": True, "compare_server_default": True})
        assert compare_metadata(migration, Base.metadata) == []
        command.check(config_for(connection))
        command.downgrade(config_for(connection), PREVIOUS)
        assert "document_evaluations" not in sa.inspect(connection).get_table_names()
        assert migration.get_current_revision() == PREVIOUS

    with Session(postgres_engine) as session:
        assert session.scalar(sa.select(PDFDocument.id).where(PDFDocument.id == document_id)) == document_id
        assert session.get(PDFLink, link_id) is not None
        assert session.get(ScrapeResult, link_id) is not None
        analysis = session.get(DocumentAIAnalysis, analysis_id)
        assert analysis is not None and analysis.result["identity"]["name"] == "Alice"
    with postgres_engine.begin() as connection:
        command.upgrade(config_for(connection), "head")
        command.check(config_for(connection))
