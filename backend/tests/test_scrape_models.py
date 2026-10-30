from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pdf.models import PDFDocument, PDFLink
from scraper.models import ScrapeResult


@pytest.mark.parametrize("payload_name, provider", [
    ("linkedin_payload", "linkedin_apify"),
    ("github_profile_payload", "github"),
    ("github_repo_payload", "github"),
])
def test_provider_payload_round_trips_without_transformation(
    migrated_postgres_engine, saved_pdf, request, payload_name, provider,
):
    payload = request.getfixturevalue(payload_name)
    link_id = saved_pdf.link_ids[0]
    with Session(migrated_postgres_engine) as session:
        session.add(ScrapeResult(
            link_id=link_id, provider=provider, status="succeeded", data=payload,
        ))
        session.commit()

    with Session(migrated_postgres_engine) as session:
        result = session.get(ScrapeResult, link_id)
        assert result is not None
        assert result.data == payload
        assert result.attempted_at.utcoffset() is not None
        assert result.link.id == link_id
        assert result.link.scrape_result is result


@pytest.mark.parametrize("invalid_status", ["not_scraped", "queued", ""])
def test_invalid_persisted_status_is_rejected(
    migrated_postgres_engine, saved_pdf, invalid_status,
):
    with pytest.raises(IntegrityError) as caught:
        with migrated_postgres_engine.begin() as connection:
            connection.execute(sa.insert(ScrapeResult), {
                "link_id": saved_pdf.link_ids[0], "status": invalid_status,
            })

    assert getattr(caught.value.orig, "sqlstate", None) == "23514"


def test_result_requires_an_existing_link(migrated_postgres_engine):
    with pytest.raises(IntegrityError) as caught:
        with migrated_postgres_engine.begin() as connection:
            connection.execute(sa.insert(ScrapeResult), {
                "link_id": uuid4(), "status": "skipped",
            })

    assert getattr(caught.value.orig, "sqlstate", None) == "23503"


def test_primary_key_prevents_a_second_result(migrated_postgres_engine, saved_pdf):
    values = {"link_id": saved_pdf.link_ids[0], "status": "skipped"}
    with migrated_postgres_engine.begin() as connection:
        connection.execute(sa.insert(ScrapeResult), values)

    with pytest.raises(IntegrityError) as caught:
        with migrated_postgres_engine.begin() as connection:
            connection.execute(sa.insert(ScrapeResult), values)

    assert getattr(caught.value.orig, "sqlstate", None) == "23505"


@pytest.mark.parametrize("delete_document, use_orm", [
    (False, False), (True, False), (False, True), (True, True),
])
def test_deleting_link_or_document_cascades_to_result(
    migrated_postgres_engine, saved_pdf, delete_document, use_orm,
):
    link_id = saved_pdf.link_ids[0]
    with Session(migrated_postgres_engine) as session:
        session.add(ScrapeResult(link_id=link_id, status="skipped"))
        session.commit()

    model = PDFDocument if delete_document else PDFLink
    identity = saved_pdf.document_id if delete_document else link_id
    with Session(migrated_postgres_engine) as session:
        if use_orm:
            parent = session.get(model, identity)
            assert parent is not None
            if isinstance(parent, PDFDocument):
                assert any(link.scrape_result is not None for link in parent.links)
            else:
                assert parent.scrape_result is not None
            session.delete(parent)
        else:
            session.execute(sa.delete(model).where(model.id == identity))
        session.commit()

    with Session(migrated_postgres_engine) as session:
        assert session.get(ScrapeResult, link_id) is None
        assert session.get(PDFLink, link_id) is None
        if delete_document:
            assert session.scalar(sa.select(sa.func.count()).select_from(PDFLink)) == 0
