from datetime import datetime, timedelta, timezone
from hashlib import sha256
from unittest.mock import Mock
from uuid import UUID, uuid4

from pydantic import ValidationError
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai.models import DocumentAIAnalysis
from ai.prompts.cv_analysis import CV_ANALYSIS_PROMPT_VERSION
from ai.repository import DocumentAIAnalysisRepository, hash_source_text
from ai.schemas.cv_analysis import CVAnalysis, CV_ANALYSIS_SCHEMA_VERSION
from pdf.models import PDFDocument


@pytest.fixture
def analysis():
    return CVAnalysis.model_validate({
        "identity": {"name": "Alice Müller", "evidence": [{"quote": "Alice Müller"}]},
        "work_experience": [{
            "company": "Example", "start_date": "2022", "is_current": True,
            "responsibilities": ["Build APIs"], "evidence": [{"quote": "Build APIs", "page_number": 1}],
        }],
        "skills": [{"name": "Python", "evidence": [{"quote": "Python"}]}],
        "education": [{"institution": "Example University", "end_date": None}],
        "missing_or_unclear_information": ["Graduation date"],
    })


@pytest.fixture
def repository(migrated_postgres_engine, saved_pdf):
    with Session(migrated_postgres_engine, autoflush=False) as session:
        yield DocumentAIAnalysisRepository(session)


def create(repository, document_id, analysis, **overrides):
    arguments = {
        "analysis": analysis, "analyzed_text": "Alice Müller\nPython",
        "model_name": "test-model", "prompt_version": CV_ANALYSIS_PROMPT_VERSION,
        "schema_version": CV_ANALYSIS_SCHEMA_VERSION,
    }
    arguments.update(overrides)
    return repository.create(document_id, **arguments)


def test_create_serializes_exact_metadata_and_survives_new_session(
    repository, saved_pdf, migrated_postgres_engine, analysis,
):
    text = "  Alice Müller\nPython  "
    before = datetime.now(timezone.utc)
    saved = create(repository, saved_pdf.document_id, analysis, analyzed_text=text)
    assert isinstance(saved.id, UUID)
    assert saved.created_at.tzinfo is not None
    assert saved.created_at >= before
    assert saved.document_id == saved_pdf.document_id
    assert saved.result == analysis.model_dump(mode="json")
    assert saved.source_hash == sha256(text.encode("utf-8")).hexdigest()
    assert saved.model_name == "test-model"
    assert saved.prompt_version == CV_ANALYSIS_PROMPT_VERSION
    assert saved.schema_version == CV_ANALYSIS_SCHEMA_VERSION
    assert repository.deserialize_result(saved) == analysis
    identity = saved.id
    repository.session.commit()

    with Session(migrated_postgres_engine) as session:
        fresh = DocumentAIAnalysisRepository(session)
        loaded = fresh.get_by_id(identity)
        assert loaded is not None
        session.expunge_all()
        session.close()
        result = fresh.deserialize_result(loaded)
        assert result == analysis
        assert result.work_experience[0].evidence[0].page_number == 1
        assert result.identity.email is None


def test_missing_reads_do_not_create_rows(repository, saved_pdf):
    assert repository.get_by_id(uuid4()) is None
    assert repository.get_latest_for_document(saved_pdf.document_id) is None
    assert repository.get_latest_for_document(uuid4()) is None
    assert repository.find_by_cache_key(
        saved_pdf.document_id, source_hash=hash_source_text("Alice"), model_name="test-model",
        prompt_version="1", schema_version="1",
    ) is None
    assert repository.session.scalar(sa.select(sa.func.count()).select_from(DocumentAIAnalysis)) == 0


def test_latest_and_cache_lookup_use_creation_time_then_uuid_and_document_scope(repository, saved_pdf, analysis):
    now = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)
    other = PDFDocument(filename="other.pdf", content="Alice")
    repository.session.add(other)
    repository.session.flush()
    for number, document_id, timestamp in (
        (9, saved_pdf.document_id, now - timedelta(days=1)),
        (1, saved_pdf.document_id, now),
        (2, saved_pdf.document_id, now),
        (10, other.id, now + timedelta(days=1)),
    ):
        row = create(repository, document_id, analysis)
        row.id = UUID(int=number)
        row.created_at = timestamp
    repository.session.flush()
    repository.session.expunge_all()

    latest = repository.get_latest_for_document(saved_pdf.document_id)
    match = repository.find_by_cache_key(
        saved_pdf.document_id, source_hash=hash_source_text("Alice Müller\nPython"),
        model_name="test-model", prompt_version=CV_ANALYSIS_PROMPT_VERSION,
        schema_version=CV_ANALYSIS_SCHEMA_VERSION,
    )
    assert latest is not None and match is not None
    assert latest.id == match.id == UUID(int=2)
    assert repository.session.scalar(sa.select(sa.func.count()).select_from(DocumentAIAnalysis)) == 4


@pytest.mark.parametrize("field", ["document_id", "source_hash", "model_name", "prompt_version", "schema_version"])
def test_cache_lookup_matches_every_metadata_component(repository, saved_pdf, analysis, field):
    create(repository, saved_pdf.document_id, analysis)
    arguments = {
        "source_hash": hash_source_text("Alice Müller\nPython"), "model_name": "test-model",
        "prompt_version": CV_ANALYSIS_PROMPT_VERSION, "schema_version": CV_ANALYSIS_SCHEMA_VERSION,
    }
    document_id = saved_pdf.document_id
    if field == "document_id":
        document_id = uuid4()
    else:
        arguments[field] = "0" * 64 if field == "source_hash" else "different-version"

    assert repository.find_by_cache_key(document_id, **arguments) is None


def test_repository_does_not_commit_and_caller_rollback_discards_rows(
    repository, saved_pdf, migrated_postgres_engine, analysis, monkeypatch,
):
    commit = Mock(side_effect=AssertionError("Repository must not commit"))
    monkeypatch.setattr(repository.session, "commit", commit)
    row = create(repository, saved_pdf.document_id, analysis)
    identity = row.id
    with Session(migrated_postgres_engine) as other:
        assert DocumentAIAnalysisRepository(other).get_by_id(identity) is None
    repository.session.rollback()
    assert repository.get_by_id(identity) is None
    commit.assert_not_called()


def test_nonexistent_document_is_rejected_by_foreign_key(repository, analysis):
    with pytest.raises(IntegrityError):
        create(repository, uuid4(), analysis)
    repository.session.rollback()
    assert repository.session.scalar(sa.select(sa.func.count()).select_from(DocumentAIAnalysis)) == 0


def test_document_delete_cascades_to_analyses(repository, saved_pdf, analysis):
    row = create(repository, saved_pdf.document_id, analysis)
    identity = row.id
    repository.session.commit()
    repository.session.execute(sa.delete(PDFDocument).where(PDFDocument.id == saved_pdf.document_id))
    repository.session.commit()
    repository.session.expunge_all()

    assert repository.get_by_id(identity) is None


def test_invalid_stored_payload_fails_schema_validation(repository, saved_pdf, analysis):
    row = create(repository, saved_pdf.document_id, analysis)
    identity = row.id
    row.result = {"identity": {"name": "Alice"}, "skills": [{"unexpected": True}]}
    repository.session.commit()
    repository.session.expunge_all()
    loaded = repository.get_by_id(identity)
    assert loaded is not None

    with pytest.raises(ValidationError):
        repository.deserialize_result(loaded)


@pytest.mark.parametrize("overrides", [
    {"analyzed_text": "\n\t "}, {"model_name": ""}, {"prompt_version": " "},
    {"schema_version": ""}, {"model_name": "a" * 256}, {"prompt_version": "a" * 51},
    {"schema_version": "a" * 51},
])
def test_invalid_metadata_is_rejected_before_database_access(analysis, overrides):
    session = Mock(spec=Session)
    with pytest.raises(ValueError):
        create(DocumentAIAnalysisRepository(session), uuid4(), analysis, **overrides)
    session.add.assert_not_called()
    session.flush.assert_not_called()
    session.commit.assert_not_called()


def test_source_hash_is_sha256_of_exact_utf8_input():
    assert hash_source_text("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert hash_source_text("Alice ") != hash_source_text("Alice")
    assert hash_source_text("é") != hash_source_text("e\u0301")
