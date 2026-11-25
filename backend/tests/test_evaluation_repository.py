from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai.models import DocumentEvaluation
from ai.repository import DocumentEvaluationRepository, hash_source_text
from ai.schemas import CandidateContext, CandidateEvaluation
from ai.scoring import score_evaluation
from pdf.models import PDFDocument


@pytest.fixture
def evaluation():
    return score_evaluation(CandidateEvaluation.model_validate({
        "criteria": [{
            "criterion_id": "python", "name": "Python", "description": "Build Python APIs",
            "weight": 100, "required": True, "status": "partial",
            "evidence": [{"source": "pdf", "link_id": None, "quote": "Python"}],
            "explanation": "Python is listed; API depth is only partly demonstrated.",
        }], "summary": "Python experience is partly documented.",
    }))


@pytest.fixture
def repository(migrated_postgres_engine):
    with Session(migrated_postgres_engine, autoflush=False) as session:
        yield DocumentEvaluationRepository(session)


def create(repository, document_id, evaluation, **overrides):
    arguments = {
        "job_description": "  Python developer  ",
        "candidate_context": CandidateContext(document_id=document_id, pdf_text="Python"),
        "result": evaluation, "model_name": "test-model", "prompt_version": "1", "schema_version": "1",
    }
    arguments.update(overrides)
    return repository.create(document_id, **arguments)


def test_append_serialization_provenance_and_new_session(repository, saved_pdf, evaluation, migrated_postgres_engine):
    row = create(repository, saved_pdf.document_id, evaluation)
    assert isinstance(row.id, UUID)
    assert row.created_at.tzinfo is not None
    assert row.job_description == "Python developer"
    assert row.job_description_hash == hash_source_text("Python developer")
    assert row.context_hash == hash_source_text(CandidateContext(
        document_id=saved_pdf.document_id, pdf_text="Python",
    ).to_json())
    assert row.result == evaluation.model_dump(mode="json")
    assert row.result["score"] == 50
    identity = row.id
    second = create(repository, saved_pdf.document_id, evaluation)
    assert second.id != identity
    repository.session.commit()

    with Session(migrated_postgres_engine) as session:
        fresh = DocumentEvaluationRepository(session)
        loaded = fresh.get_for_document(saved_pdf.document_id, identity)
        assert loaded is not None
        result = fresh.deserialize_result(loaded)
        context = fresh.deserialize_context(loaded)
    assert result == evaluation
    assert context.pdf_text == "Python"
    assert context.scraped_profiles == []


def test_reads_scope_and_order_ties_by_uuid(repository, saved_pdf, evaluation):
    other = PDFDocument(filename="other.pdf", identifier="other.pdf", content="Python")
    repository.session.add(other)
    repository.session.flush()
    timestamp = datetime(2026, 11, 11, tzinfo=timezone.utc)
    for number, document_id in [(1, saved_pdf.document_id), (2, saved_pdf.document_id), (3, other.id)]:
        row = create(repository, document_id, evaluation)
        row.id, row.created_at = UUID(int=number), timestamp
    repository.session.flush()
    assert [row.id for row in repository.list_for_document(saved_pdf.document_id)] == [UUID(int=2), UUID(int=1)]
    assert repository.get_for_document(saved_pdf.document_id, UUID(int=3)) is None
    assert repository.list_for_document(uuid4()) == []
    match = repository.find_by_cache_key(
        saved_pdf.document_id, job_description_hash=hash_source_text("Python developer"),
        context_hash=hash_source_text(CandidateContext(
            document_id=saved_pdf.document_id, pdf_text="Python",
        ).to_json()), model_name="test-model", prompt_version="1", schema_version="1",
    )
    assert match is not None and match.id == UUID(int=2)


@pytest.mark.parametrize("field", [
    "document_id", "job_description_hash", "context_hash", "model_name", "prompt_version", "schema_version",
])
def test_cache_matches_every_component(repository, saved_pdf, evaluation, field):
    row = create(repository, saved_pdf.document_id, evaluation)
    arguments = {
        "document_id": saved_pdf.document_id, "job_description_hash": row.job_description_hash,
        "context_hash": row.context_hash, "model_name": "test-model", "prompt_version": "1", "schema_version": "1",
    }
    arguments[field] = uuid4() if field == "document_id" else "different"
    assert repository.find_by_cache_key(**arguments) is None


def test_repository_does_not_commit_and_rollback_discards_rows(
    repository, saved_pdf, evaluation, migrated_postgres_engine, monkeypatch,
):
    commit = Mock(side_effect=AssertionError("Repository cannot commit"))
    monkeypatch.setattr(repository.session, "commit", commit)
    row = create(repository, saved_pdf.document_id, evaluation)
    identity = row.id
    with Session(migrated_postgres_engine) as session:
        assert DocumentEvaluationRepository(session).get_for_document(saved_pdf.document_id, identity) is None
    repository.session.rollback()
    assert repository.get_for_document(saved_pdf.document_id, identity) is None
    commit.assert_not_called()


def test_missing_document_foreign_key_and_document_delete_cascade(repository, saved_pdf, evaluation):
    with pytest.raises(IntegrityError):
        create(repository, uuid4(), evaluation)
    repository.session.rollback()
    row = create(repository, saved_pdf.document_id, evaluation)
    identity = row.id
    repository.session.commit()
    repository.session.execute(sa.delete(PDFDocument).where(PDFDocument.id == saved_pdf.document_id))
    repository.session.commit()
    repository.session.expunge_all()
    assert repository.get_for_document(saved_pdf.document_id, identity) is None


@pytest.mark.parametrize("overrides", [
    {"job_description": " \n"}, {"model_name": ""}, {"prompt_version": " "}, {"schema_version": ""},
    {"model_name": "x" * 256}, {"prompt_version": "x" * 51}, {"schema_version": "x" * 51},
])
def test_invalid_metadata_prevents_writes(evaluation, overrides):
    session = Mock(spec=Session)
    with pytest.raises(ValueError):
        create(DocumentEvaluationRepository(session), uuid4(), evaluation, **overrides)
    session.add.assert_not_called()
    session.flush.assert_not_called()
    session.commit.assert_not_called()


def test_context_must_match_document_before_write(evaluation):
    session = Mock(spec=Session)
    with pytest.raises(ValueError, match="belong"):
        create(DocumentEvaluationRepository(session), uuid4(), evaluation,
               candidate_context=CandidateContext(document_id=uuid4(), pdf_text="Python"))
    session.add.assert_not_called()


def test_corrupt_saved_result_is_not_silently_returned(repository, saved_pdf, evaluation):
    row = create(repository, saved_pdf.document_id, evaluation)
    row.result = {"criteria": [], "summary": "Malformed"}
    with pytest.raises(ValidationError):
        repository.deserialize_result(row)
