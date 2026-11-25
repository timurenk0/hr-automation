from datetime import datetime, timezone
from uuid import uuid4

from pydantic import ValidationError
import pytest

from core.exception_handlers import ErrorBody, ErrorResponse
from scraper.schemas import (
    ScrapeDocumentRequest, ScrapeDocumentResponse, ScrapeLinkResult, ScrapeStatus,
)


def test_explicit_all_selects_all_links():
    request = ScrapeDocumentRequest.model_validate({"link_ids": "all"})

    assert request.link_ids == "all"
    assert request.refresh is False


@pytest.mark.parametrize("body", [
    {}, {"refresh": True}, {"link_ids": None}, {"link_ids": []},
    {"link_ids": "ALL"}, {"link_ids": " all "}, {"link_ids": "some"},
    {"link_ids": str(uuid4())}, {"link_ids": True}, {"link_ids": 1},
    {"link_ids": [str(uuid4()), "all"]}, {"link_ids": [str(uuid4()), None]},
    {"link_ids": [str(uuid4()), 1]}, {"link_ids": [str(uuid4()), {}]},
    {"link_ids": [str(uuid4()), [str(uuid4())]]},
])
def test_invalid_or_implicit_link_selection_is_rejected(body):
    with pytest.raises(ValidationError):
        ScrapeDocumentRequest.model_validate(body)


@pytest.mark.parametrize("refresh", [True, False])
@pytest.mark.parametrize("link_ids", ["all", [str(uuid4())]])
def test_refresh_accepts_actual_booleans(refresh, link_ids):
    request = ScrapeDocumentRequest.model_validate({"link_ids": link_ids, "refresh": refresh})
    assert request.refresh is refresh


@pytest.mark.parametrize("refresh", [None, "true", "false", "1", "0", 0, 1, 0.0, 1.0, [], {}])
@pytest.mark.parametrize("link_ids", ["all", [str(uuid4())]])
def test_refresh_rejects_coerced_booleans(refresh, link_ids):
    with pytest.raises(ValidationError):
        ScrapeDocumentRequest.model_validate({"link_ids": link_ids, "refresh": refresh})


@pytest.mark.parametrize("link_ids", ["all", [str(uuid4())]])
def test_unknown_fields_are_rejected_for_both_selections(link_ids):
    with pytest.raises(ValidationError):
        ScrapeDocumentRequest.model_validate({"link_ids": link_ids, "unknown_field": True})


@pytest.mark.parametrize("link_ids", ["all", [str(uuid4())]])
def test_valid_selection_round_trip_preserves_default_refresh(link_ids):
    request = ScrapeDocumentRequest.model_validate({"link_ids": link_ids})
    assert request.refresh is False
    assert request.model_dump(mode="json") == {"link_ids": link_ids, "refresh": False}
    assert ScrapeDocumentRequest.model_validate_json(request.model_dump_json()) == request


def test_link_ids_validate_and_deduplicate_in_order():
    first, second = uuid4(), uuid4()
    request = ScrapeDocumentRequest.model_validate({
        "link_ids": [str(first), str(second), str(first), str(second)],
        "refresh": True,
    })

    assert request.link_ids == [first, second]
    assert request.refresh is True
    with pytest.raises(ValidationError):
        ScrapeDocumentRequest.model_validate({"link_ids": ["invalid-uuid"]})


def test_never_scraped_response_has_no_persisted_attempt():
    result = ScrapeLinkResult(
        link_id=uuid4(), url="https://github.com/alice", platform="github",
        supported=False, status=ScrapeStatus.NOT_SCRAPED,
    )

    assert result.supported is False
    assert result.model_dump(mode="json")["status"] == "not_scraped"
    assert result.data is result.error is result.attempted_at is result.scraped_at is None


@pytest.mark.parametrize("status", list(ScrapeStatus))
def test_public_status_values_serialize(status):
    result = ScrapeLinkResult(
        link_id=uuid4(), url="https://example.com", platform="example",
        supported=False, status=status,
    )

    assert result.model_dump(mode="json")["status"] == status.value


def test_payload_timestamps_and_existing_error_body_round_trip(linkedin_payload):
    now = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
    error = ErrorBody(code="PROVIDER_UNAVAILABLE", message="Provider unavailable.")
    result = ScrapeLinkResult(
        link_id=uuid4(), url="https://www.linkedin.com/in/alice", platform="linkedin",
        supported=True, status=ScrapeStatus.FAILED, data=linkedin_payload,
        error=error, attempted_at=now, scraped_at=now,
    )
    response = ScrapeDocumentResponse(document_id=uuid4(), results=[result])
    payload = response.model_dump(mode="json")

    assert payload["results"][0]["data"] == linkedin_payload
    assert payload["results"][0]["attempted_at"] == "2026-10-30T12:00:00Z"
    assert payload["results"][0]["scraped_at"] == "2026-10-30T12:00:00Z"
    assert payload["results"][0]["error"] == ErrorResponse(error=error).model_dump()["error"]
    assert set(payload["results"][0]) == {
        "link_id", "url", "platform", "supported", "status", "data", "error",
        "attempted_at", "scraped_at",
    }
    assert ScrapeDocumentResponse.model_validate_json(response.model_dump_json()) == response


@pytest.mark.parametrize("field", ["attempted_at", "scraped_at"])
def test_response_rejects_naive_timestamps(field):
    payload = {
        "link_id": str(uuid4()), "url": "https://example.com", "platform": "example",
        "supported": False, "status": "skipped", field: "2026-10-30T12:00:00",
    }

    with pytest.raises(ValidationError, match="timezone"):
        ScrapeLinkResult.model_validate(payload)
