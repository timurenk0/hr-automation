from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.orm import Session

from scraper.models import ScrapeResult
from scraper.repository import ScrapeResultRepository


@pytest.fixture
def repository(migrated_postgres_engine, saved_pdf):
    with Session(migrated_postgres_engine, autoflush=False) as session:
        yield ScrapeResultRepository(session)


def test_never_scraped_reads_do_not_create_rows(repository, saved_pdf):
    assert repository.get_by_link_id(saved_pdf.link_ids[0]) is None
    assert repository.get_by_link_id(uuid4()) is None
    assert repository.get_by_link_ids(saved_pdf.link_ids) == []
    assert repository.session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult)) == 0


def test_success_is_durable_in_new_sessions_and_updates_identity_map(
    repository, saved_pdf, migrated_postgres_engine, linkedin_payload,
):
    link_id = saved_pdf.link_ids[1]
    first_time = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)
    first = repository.upsert_result(
        link_id, provider="linkedin_apify", status="succeeded",
        data=linkedin_payload, attempted_at=first_time,
    )
    assert first.data == linkedin_payload
    assert first.attempted_at == first.scraped_at == first_time
    assert first.error_code is None
    assert repository.get_by_link_id(link_id) is first

    second_time = first_time + timedelta(minutes=1)
    updated = {**linkedin_payload, "headline": "Senior Engineer"}
    second = repository.upsert_result(
        link_id, provider="linkedin_apify", status="succeeded",
        data=updated, error_code="OLD_ERROR", attempted_at=second_time,
    )
    assert second is first
    assert first.data == updated
    assert first.attempted_at == first.scraped_at == second_time
    assert first.error_code is None
    repository.session.commit()

    with Session(migrated_postgres_engine) as session:
        reloaded = ScrapeResultRepository(session).get_by_link_id(link_id)
        assert reloaded is not None
        assert reloaded.data == updated
        assert reloaded.provider == "linkedin_apify"
        assert session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult)) == 1


def test_batch_read_uses_one_query_and_empty_input_uses_none(
    repository, saved_pdf, migrated_postgres_engine,
):
    for link_id in saved_pdf.link_ids[:2]:
        repository.upsert_result(link_id, provider="github", status="succeeded", data={})
    queries = []

    def record(conn, cursor, statement, parameters, context, many):
        queries.append(statement)

    event.listen(migrated_postgres_engine, "before_cursor_execute", record)
    try:
        assert repository.get_by_link_ids([]) == []
        assert queries == []
        results = repository.get_by_link_ids([
            *saved_pdf.link_ids, saved_pdf.link_ids[0], uuid4(),
        ])
        assert {result.link_id for result in results} == set(saved_pdf.link_ids[:2])
        assert len(queries) == 1
    finally:
        event.remove(migrated_postgres_engine, "before_cursor_execute", record)


@pytest.mark.parametrize("status", ["failed", "skipped"])
def test_first_unsuccessful_attempt_has_sql_null_payload(repository, saved_pdf, status):
    before = datetime.now(timezone.utc)
    result = repository.upsert_result(
        saved_pdf.link_ids[0], provider=None if status == "skipped" else "github",
        status=status, error_code="UNSUPPORTED_URL" if status == "skipped" else "TIMEOUT",
        data={"must_not_be_saved": True},
    )

    assert result.status == status
    assert result.attempted_at >= before
    assert result.data is result.scraped_at is None
    assert repository.session.scalar(
        sa.select(ScrapeResult.data.is_(None)).where(ScrapeResult.link_id == result.link_id)
    ) is True


@pytest.mark.parametrize("status", ["failed", "skipped"])
def test_refresh_retains_success_until_later_success(
    repository, saved_pdf, migrated_postgres_engine, github_profile_payload, status,
):
    link_id = saved_pdf.link_ids[0]
    success_time = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)
    repository.upsert_result(
        link_id, provider="github", status="succeeded", data=github_profile_payload,
        attempted_at=success_time,
    )
    repository.session.commit()
    attempt = success_time + timedelta(minutes=5)
    result = repository.upsert_result(
        link_id, provider=None if status == "skipped" else "github", status=status,
        error_code="UNSUPPORTED_URL" if status == "skipped" else "RATE_LIMITED",
        attempted_at=attempt,
    )

    assert result.status == status
    assert result.error_code == ("UNSUPPORTED_URL" if status == "skipped" else "RATE_LIMITED")
    assert result.attempted_at == attempt
    assert result.data == github_profile_payload
    assert result.scraped_at == success_time
    assert result.provider == (None if status == "skipped" else "github")
    repository.session.commit()
    with Session(migrated_postgres_engine) as session:
        reloaded = session.get(ScrapeResult, link_id)
        assert reloaded is not None
        assert reloaded.data == github_profile_payload
        assert reloaded.scraped_at == success_time

    final_time = attempt + timedelta(minutes=1)
    final = repository.upsert_result(
        link_id, provider="github", status="succeeded", data={"profile": {"updated": True}},
        attempted_at=final_time,
    )
    assert final.error_code is None
    assert final.status == "succeeded"
    assert final.data == {"profile": {"updated": True}}
    assert final.scraped_at == final.attempted_at == final_time


def test_repeated_skips_update_attempt_without_creating_history(repository, saved_pdf):
    link_id = saved_pdf.link_ids[2]
    first = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)
    repository.upsert_result(
        link_id, provider=None, status="skipped", error_code="UNSUPPORTED_URL",
        attempted_at=first,
    )
    latest = repository.upsert_result(
        link_id, provider=None, status="skipped", attempted_at=first + timedelta(minutes=1),
    )

    assert latest.error_code is None
    assert latest.provider is None
    assert latest.data is latest.scraped_at is None
    assert latest.attempted_at == first + timedelta(minutes=1)
    assert repository.session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult)) == 1


def test_repository_leaves_insert_and_update_uncommitted(
    repository, saved_pdf, migrated_postgres_engine,
):
    link_id = saved_pdf.link_ids[0]
    repository.upsert_result(link_id, provider="github", status="succeeded", data={"v": 1})
    with Session(migrated_postgres_engine) as other:
        assert other.get(ScrapeResult, link_id) is None
    repository.session.rollback()
    assert repository.get_by_link_id(link_id) is None

    repository.upsert_result(link_id, provider="github", status="succeeded", data={"v": 1})
    repository.session.commit()
    repository.upsert_result(link_id, provider="github", status="succeeded", data={"v": 2})
    with Session(migrated_postgres_engine) as other:
        result = other.get(ScrapeResult, link_id)
        assert result is not None
        assert result.data == {"v": 1}
    repository.session.rollback()
    restored = repository.get_by_link_id(link_id)
    assert restored is not None
    assert restored.data == {"v": 1}


@pytest.mark.parametrize("second_status", ["succeeded", "failed"])
def test_concurrent_upserts_keep_one_row_and_preserve_success(
    migrated_postgres_engine, saved_pdf, second_status,
):
    barrier = Barrier(2)
    link_id = saved_pdf.link_ids[0]

    def attempt(number):
        with Session(migrated_postgres_engine) as session:
            barrier.wait(timeout=10)
            status = "succeeded" if number == 1 else second_status
            ScrapeResultRepository(session).upsert_result(
                link_id, provider="github", status=status,
                data={"attempt": number}, error_code="TIMEOUT" if status == "failed" else None,
            )
            session.commit()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(attempt, number) for number in (1, 2)]
        for future in futures:
            future.result(timeout=15)

    with Session(migrated_postgres_engine) as session:
        assert session.scalar(sa.select(sa.func.count()).select_from(ScrapeResult)) == 1
        result = session.get(ScrapeResult, link_id)
        assert result is not None
        assert result.data in ({"attempt": 1}, {"attempt": 2})
        assert result.scraped_at is not None
        if second_status == "failed":
            assert result.data == {"attempt": 1}


@pytest.mark.parametrize("overrides", [
    {"status": "not_scraped"},
    {"data": None},
    {"data": []},
    {"provider": None},
    {"status": "failed", "error_code": None},
    {"attempted_at": datetime(2026, 10, 30, 12)},
])
def test_invalid_upsert_input_does_not_touch_database(overrides):
    session = Mock(spec=Session)
    arguments = {"provider": "github", "status": "succeeded", "data": {}}
    arguments.update(overrides)

    with pytest.raises(ValueError):
        ScrapeResultRepository(session).upsert_result(uuid4(), **arguments)

    session.scalars.assert_not_called()
    session.commit.assert_not_called()
