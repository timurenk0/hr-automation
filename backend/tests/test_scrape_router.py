from datetime import datetime, timedelta, timezone
import logging
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest

from core.exception_handlers import ErrorBody
from pdf.exceptions import PDFDatabaseUnavailableError, PDFNotFoundError, PDFPersistenceError
from scraper.dependencies import get_provider_registry, get_scrape_document_service
from scraper.exceptions import InvalidLinkSelectionError
from scraper.schemas import ScrapeDocumentRequest, ScrapeDocumentResponse, ScrapeLinkResult, ScrapeStatus
from scraper.service import ScrapeDocumentService


@pytest.fixture
def context(github_profile_payload, linkedin_payload):
    from main import app

    now = datetime(2026, 10, 30, 15, tzinfo=timezone.utc)
    document_id = uuid4()
    response = ScrapeDocumentResponse(document_id=document_id, results=[
        ScrapeLinkResult(
            link_id=uuid4(), url="https://github.com/alice", platform="github", supported=True,
            status=ScrapeStatus.SUCCEEDED, data=github_profile_payload,
            attempted_at=now, scraped_at=now,
        ),
        ScrapeLinkResult(
            link_id=uuid4(), url="https://linkedin.com/in/alice", platform="linkedin", supported=True,
            status=ScrapeStatus.FAILED, data=linkedin_payload,
            error=ErrorBody(code="PROVIDER_TIMEOUT", message="The scraping provider timed out."),
            attempted_at=now, scraped_at=now - timedelta(days=1),
        ),
        ScrapeLinkResult(
            link_id=uuid4(), url="https://example.com", platform="example", supported=False,
            status=ScrapeStatus.SKIPPED,
            error=ErrorBody(code="UNSUPPORTED_URL", message="This URL has no supported scraping provider."),
            attempted_at=now,
        ),
    ])
    service = Mock(spec=ScrapeDocumentService)
    service.scrape_document.return_value = response
    service.get_document_results.return_value = response
    guard = Mock(side_effect=AssertionError("Route must use the overridden service"))
    original = app.dependency_overrides.copy()
    app.dependency_overrides[get_scrape_document_service] = lambda: service
    app.dependency_overrides[get_provider_registry] = guard

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield SimpleNamespace(
                app=app, client=client, service=service, response=response,
                url=f"/api/pdf/{document_id}/scrape",
            )
        guard.assert_not_called()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original)


@pytest.mark.parametrize("mode", ["all", "subset", "duplicates", "refresh"])
def test_post_awaits_service_once_with_validated_arguments(context, mode):
    identities = [result.link_id for result in context.response.results[:2]]
    body = {"link_ids": "all"}
    expected_ids = None
    if mode in {"subset", "duplicates"}:
        expected_ids = list(reversed(identities))
        body = {"link_ids": [str(identity) for identity in expected_ids]}
        if mode == "duplicates":
            body["link_ids"].append(str(expected_ids[0]))
        context.service.scrape_document.return_value = ScrapeDocumentResponse(
            document_id=context.response.document_id,
            results=list(reversed(context.response.results[:2])),
        )
    elif mode == "refresh":
        body = {"link_ids": "all", "refresh": True}

    response = context.client.post(context.url, json=body)

    assert response.status_code == 200
    assert response.json() == context.service.scrape_document.return_value.model_dump(mode="json")
    context.service.scrape_document.assert_awaited_once_with(
        context.response.document_id, link_ids=expected_ids, refresh=mode == "refresh",
    )
    context.service.get_document_results.assert_not_awaited()


@pytest.mark.parametrize("method", ["post", "get"])
def test_mixed_results_preserve_nested_payloads_failed_cache_and_timestamps(context, method):
    response = (context.client.post(context.url, json={"link_ids": "all"}) if method == "post"
                else context.client.get(context.url))

    assert response.status_code == 200
    assert response.json() == context.response.model_dump(mode="json")
    failed = response.json()["results"][1]
    assert failed["status"] == "failed"
    assert failed["data"]["experience"][0]["startDate"] == {"year": 2023, "month": 4}
    assert failed["scraped_at"] == "2026-10-29T15:00:00Z"
    assert failed["attempted_at"] == "2026-10-30T15:00:00Z"
    assert failed["error"]["details"] == []


def test_get_only_awaits_read_operation(context):
    response = context.client.get(context.url)

    assert response.status_code == 200
    context.service.get_document_results.assert_awaited_once_with(context.response.document_id)
    context.service.scrape_document.assert_not_awaited()


def test_get_never_scraped_result_has_null_state(context):
    result = ScrapeLinkResult(
        link_id=uuid4(), url="https://github.com/alice", platform="github",
        supported=True, status=ScrapeStatus.NOT_SCRAPED,
    )
    context.service.get_document_results.return_value = ScrapeDocumentResponse(
        document_id=context.response.document_id, results=[result],
    )

    response = context.client.get(context.url)

    assert response.status_code == 200
    assert response.json()["results"][0] == result.model_dump(mode="json")


@pytest.mark.parametrize("method", ["post", "get"])
def test_empty_document_returns_empty_list(context, method):
    empty = ScrapeDocumentResponse(document_id=context.response.document_id, results=[])
    context.service.scrape_document.return_value = empty
    context.service.get_document_results.return_value = empty

    response = (context.client.post(context.url, json={"link_ids": "all"}) if method == "post"
                else context.client.get(context.url))

    assert response.status_code == 200
    assert response.json() == {"document_id": str(context.response.document_id), "results": []}


@pytest.mark.parametrize("body", [
    None, {}, [], "private-body-value", {"link_ids": None}, {"link_ids": []},
    {"link_ids": ["private-uuid-value"]}, {"link_ids": "private-body-value"},
    {"refresh": True}, {"link_ids": "ALL"}, {"link_ids": " all "},
    {"link_ids": [str(uuid4()), "all"]}, {"link_ids": [str(uuid4()), None]},
    {"link_ids": [str(uuid4()), True]}, {"link_ids": [str(uuid4()), {}]},
    {"link_ids": "all", "unknown_field": "private-value"},
    {"link_ids": "all", "refresh": "true"}, {"link_ids": "all", "refresh": "false"},
    {"link_ids": "all", "refresh": 1}, {"link_ids": "all", "refresh": 0},
    {"link_ids": "all", "refresh": None}, {"link_ids": "all", "refresh": {}},
])
def test_invalid_request_bodies_use_existing_validation_envelope(context, body):
    response = context.client.post(context.url, json=body)

    assert response.status_code == 422
    error = response.json()["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == "REQUEST_VALIDATION_FAILED"
    assert all(set(issue) == {"location", "message"} for issue in error["details"])
    assert "private-" not in response.text
    context.service.scrape_document.assert_not_awaited()
    context.service.get_document_results.assert_not_awaited()


def test_malformed_json_uses_safe_validation_contract(context):
    response = context.client.post(
        context.url, content='{"private-token":', headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    assert "private-token" not in response.text
    context.service.scrape_document.assert_not_awaited()


@pytest.mark.parametrize("method", ["post", "get"])
def test_invalid_document_uuid_never_invokes_service(context, method):
    url = "/api/pdf/private-document-value/scrape"
    response = context.client.post(url, json={"link_ids": "all"}) if method == "post" else context.client.get(url)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "REQUEST_VALIDATION_FAILED"
    assert "private-document-value" not in response.text
    context.service.scrape_document.assert_not_awaited()
    context.service.get_document_results.assert_not_awaited()


@pytest.mark.parametrize("error_type, status, code", [
    (PDFNotFoundError, 404, "PDF_NOT_FOUND"),
    (InvalidLinkSelectionError, 422, "INVALID_LINK_SELECTION"),
    (PDFPersistenceError, 500, "PDF_PERSISTENCE_FAILED"),
    (PDFDatabaseUnavailableError, 503, "PDF_DATABASE_UNAVAILABLE"),
    (RuntimeError, 500, "INTERNAL_ERROR"),
])
@pytest.mark.parametrize("method", ["post", "get"])
def test_application_errors_preserve_contract_and_hide_internal_details(
    context, caplog, error_type, status, code, method,
):
    operation = (context.service.scrape_document if method == "post"
                 else context.service.get_document_results)
    operation.side_effect = error_type("private-sql-password-token")

    with caplog.at_level(logging.ERROR):
        response = (context.client.post(context.url, json={"link_ids": "all"}) if method == "post"
                    else context.client.get(context.url))

    assert response.status_code == status
    assert set(response.json()) == {"error"}
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["details"] == []
    assert "private-sql-password-token" not in response.text
    assert "private-sql-password-token" not in caplog.text
    operation.assert_awaited_once()


@pytest.mark.parametrize("method", ["post", "get"])
def test_response_validation_failure_does_not_retry_service(context, method):
    operation = (context.service.scrape_document if method == "post"
                 else context.service.get_document_results)
    operation.return_value = {"document_id": "private-invalid-id", "results": []}

    response = (context.client.post(context.url, json={"link_ids": "all"}) if method == "post"
                else context.client.get(context.url))

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "private-invalid-id" not in response.text
    operation.assert_awaited_once()


def test_openapi_registers_both_methods_and_existing_pdf_routes(context):
    schema = context.client.get("/openapi.json").json()
    route = schema["paths"]["/api/pdf/{document_id}/scrape"]

    assert set(route) == {"get", "post"}
    assert route["post"]["operationId"] == "scrape_pdf_document"
    assert route["get"]["operationId"] == "get_pdf_scrape_results"
    assert route["post"]["requestBody"]["required"] is True
    assert route["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/ScrapeDocumentRequest")
    request_schema = schema["components"]["schemas"]["ScrapeDocumentRequest"]
    assert request_schema["required"] == ["link_ids"]
    assert request_schema["additionalProperties"] is False
    choices = request_schema["properties"]["link_ids"]["anyOf"]
    assert {"const": "all", "type": "string"} in choices
    selection = next(choice for choice in choices if choice["type"] == "array")
    assert selection["minItems"] == 1
    assert selection["items"] == {"type": "string", "format": "uuid"}
    assert request_schema["properties"]["refresh"]["type"] == "boolean"
    assert request_schema["properties"]["refresh"]["default"] is False
    assert "requestBody" not in route["get"]
    for operation in route.values():
        assert operation["tags"] == ["Scraping"]
        assert operation["description"]
        assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/ScrapeDocumentResponse")
        assert {"404", "422", "500", "503"} <= set(operation["responses"])
    errors = route["post"]["responses"]["422"]["content"]["application/json"]["examples"]
    assert {"INVALID_LINK_SELECTION", "REQUEST_VALIDATION_FAILED"} <= set(errors)
    assert {"/api/upload-pdf", "/api/pdf", "/api/pdf/{document_id}"} <= set(schema["paths"])
    operations = [operation["operationId"] for path in schema["paths"].values() for operation in path.values()]
    assert len(operations) == len(set(operations))


@pytest.mark.parametrize("example_name", ["all_links", "selected_links", "refresh_all"])
def test_openapi_request_examples_validate_and_execute(context, example_name):
    schema = context.client.get("/openapi.json").json()
    examples = schema["paths"]["/api/pdf/{document_id}/scrape"]["post"]["requestBody"]["content"]["application/json"]["examples"]
    assert set(examples) == {"all_links", "selected_links", "refresh_all"}
    body = examples[example_name]["value"]
    assert examples[example_name]["summary"]
    assert ScrapeDocumentRequest.model_validate(body).model_dump(mode="json") == body

    response = context.client.post(context.url, json=body)

    assert response.status_code == 200
    assert response.json() == context.response.model_dump(mode="json")
    selected = None if body["link_ids"] == "all" else [UUID(value) for value in body["link_ids"]]
    context.service.scrape_document.assert_awaited_once_with(
        context.response.document_id, link_ids=selected, refresh=body["refresh"],
    )
    context.service.get_document_results.assert_not_awaited()
