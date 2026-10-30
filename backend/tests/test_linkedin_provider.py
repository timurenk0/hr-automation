import asyncio
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest

from scraper.adapters.apify.apify_actor_runner import ApifyActorRunner
from scraper.adapters.apify.harvestapi_linkedin_scraper import HarvestApiLinkedInScraper
from scraper.exceptions import ApifyConfigurationError
from scraper.scraper import ScrapeTarget


def scrape_records(records, urls):
    runner = Mock(spec=ApifyActorRunner)
    runner.run = AsyncMock(return_value=records)
    targets = [ScrapeTarget(uuid4(), url) for url in urls]
    results = asyncio.run(HarvestApiLinkedInScraper(runner).execute(targets))

    return targets, results, runner


def test_reordered_missing_and_unrelated_profiles_keep_identity(linkedin_payload):
    alice = {**linkedin_payload, "linkedinUrl": "https://WWW.linkedin.com/in/ALICE/?x=1#top"}
    charlie = {"linkedinUrl": "https://linkedin.com/in/charlie", "headline": "Charlie"}
    extra = {"linkedinUrl": "https://linkedin.com/in/unrelated", "headline": "Unrelated"}
    targets, results, runner = scrape_records([charlie, extra, alice], [
        "https://linkedin.com/in/alice", "https://linkedin.com/in/bob",
        "https://linkedin.com/in/charlie",
    ])

    assert [result.link_id for result in results] == [target.link_id for target in targets]
    assert results[0].data is alice
    assert results[0].status == results[2].status == "succeeded"
    assert results[2].data is charlie
    assert results[1].status == "failed"
    assert results[1].error_code == "MISSING_PROVIDER_RESULT"
    assert results[1].data is None
    runner.run.assert_awaited_once_with(
        actor_name="harvestapi/linkedin-profile-scraper",
        run_input={
            "profileScraperMode": "Profile details no email ($4 per 1k)",
            "queries": ["https://www.linkedin.com/in/alice", "https://www.linkedin.com/in/bob",
                        "https://www.linkedin.com/in/charlie"],
        },
    )


def test_duplicate_requested_identities_run_once_and_fan_out():
    profile = {"linkedinUrl": "https://www.linkedin.com/in/alice", "about": "Full profile"}
    targets, results, runner = scrape_records([profile], [
        "https://linkedin.com/in/Alice/", "https://www.linkedin.com/in/alice?trk=public#top",
    ])

    assert len(results) == 2
    assert results[0].link_id != results[1].link_id
    assert [result.link_id for result in results] == [target.link_id for target in targets]
    assert all(result.data is profile for result in results)
    assert runner.run.await_args.kwargs["run_input"]["queries"] == ["https://www.linkedin.com/in/alice"]


def test_conflicting_duplicate_results_fail_only_the_ambiguous_identity():
    profiles = [
        {"linkedinUrl": "https://linkedin.com/in/alice", "headline": "First"},
        {"linkedinUrl": "https://linkedin.com/in/alice/", "headline": "Conflicting"},
        {"linkedinUrl": "https://linkedin.com/in/bob", "headline": "Bob"},
    ]
    _, results, _ = scrape_records(profiles, [
        "https://linkedin.com/in/alice", "https://linkedin.com/in/bob",
    ])

    assert results[0].error_code == "AMBIGUOUS_PROVIDER_RESULT"
    assert results[0].data is None
    assert results[1].status == "succeeded"
    assert results[1].data == profiles[2]


def test_identical_duplicate_results_are_coalesced():
    record = {"linkedinUrl": "https://linkedin.com/in/alice", "headline": "Same"}
    _, results, _ = scrape_records([record, dict(record)], ["https://linkedin.com/in/alice"])

    assert results[0].status == "succeeded"
    assert results[0].data == record


@pytest.mark.parametrize("records, code", [
    ([], "MISSING_PROVIDER_RESULT"),
    ([{"linkedinUrl": "https://linkedin.com/in/unrelated"}], "MISSING_PROVIDER_RESULT"),
    ([None], "INVALID_PROVIDER_RESPONSE"), (["invalid"], "INVALID_PROVIDER_RESPONSE"),
    ([{}], "INVALID_PROVIDER_RESPONSE"), ([{"linkedinUrl": None}], "INVALID_PROVIDER_RESPONSE"),
    ([{"linkedinUrl": "https://linkedin.com/company/example"}], "INVALID_PROVIDER_RESPONSE"),
    ([{"linkedinUrl": "https://linkedin.com.evil.com/in/alice"}], "INVALID_PROVIDER_RESPONSE"),
    ([{"linkedinUrl": "https://user@linkedin.com/in/alice"}], "INVALID_PROVIDER_RESPONSE"),
    ([{"moreProfiles": [{"linkedinUrl": "https://linkedin.com/in/alice"}]}], "INVALID_PROVIDER_RESPONSE"),
    (None, "INVALID_PROVIDER_RESPONSE"), ({"items": []}, "INVALID_PROVIDER_RESPONSE"),
])
def test_missing_or_malformed_sources_never_use_position(records, code):
    targets, results, _ = scrape_records(records, ["https://linkedin.com/in/alice"])

    assert results[0].link_id == targets[0].link_id
    assert results[0].provider == "linkedin_apify"
    assert results[0].status == "failed"
    assert results[0].error_code == code
    assert results[0].data is None


def test_malformed_items_do_not_erase_well_identified_results():
    alice = {"linkedinUrl": "https://linkedin.com/in/alice", "education": [{"degree": "MSc"}]}
    _, results, _ = scrape_records([None, alice, {"firstName": "Bob"}], [
        "https://linkedin.com/in/alice", "https://linkedin.com/in/bob",
    ])

    assert results[0].data is alice
    assert results[1].error_code == "INVALID_PROVIDER_RESPONSE"


@pytest.mark.parametrize("record, code", [
    ({"status": 404}, "RESOURCE_NOT_FOUND"),
    ({"status": 500}, "INVALID_PROVIDER_RESPONSE"),
    ({"error": "sensitive-provider-error"}, "INVALID_PROVIDER_RESPONSE"),
])
def test_identified_error_record_is_not_successful_profile_data(record, code):
    _, results, _ = scrape_records([
        {"linkedinUrl": "https://linkedin.com/in/alice", **record},
    ], ["https://linkedin.com/in/alice"])

    assert results[0].status == "failed"
    assert results[0].error_code == code
    assert results[0].data is None
    assert "sensitive-provider-error" not in repr(results)


@pytest.mark.parametrize("failure, code", [
    (ApifyConfigurationError(), "MISSING_CREDENTIALS"),
    (httpx.ReadTimeout("test-secret-token"), "PROVIDER_TIMEOUT"),
    (TimeoutError("test-secret-token"), "PROVIDER_TIMEOUT"),
    (httpx.ConnectError("test-secret-token"), "PROVIDER_UNAVAILABLE"),
    (RuntimeError("test-secret-token"), "PROVIDER_UNAVAILABLE"),
])
def test_actor_failure_is_controlled_per_target(failure, code, caplog):
    runner = Mock(spec=ApifyActorRunner)
    runner.run = AsyncMock(side_effect=failure)
    targets = [ScrapeTarget(uuid4(), "https://linkedin.com/in/alice"),
               ScrapeTarget(uuid4(), "https://github.com/alice")]

    results = asyncio.run(HarvestApiLinkedInScraper(runner).execute(targets))

    assert results[0].link_id == targets[0].link_id
    assert results[0].error_code == code
    assert results[1].link_id == targets[1].link_id
    assert results[1].error_code == "UNSUPPORTED_URL"
    assert all(result.data is None for result in results)
    assert "test-secret-token" not in repr(results)
    assert "test-secret-token" not in caplog.text


def test_missing_token_fails_on_execution_without_instantiating_sdk(monkeypatch):
    client = Mock(side_effect=AssertionError("Unexpected client"))
    monkeypatch.setattr("scraper.adapters.apify.apify_actor_runner.ApifyClientAsync", client)
    target = ScrapeTarget(uuid4(), "https://linkedin.com/in/alice")

    result = asyncio.run(HarvestApiLinkedInScraper(ApifyActorRunner("")).execute([target]))[0]

    assert result.error_code == "MISSING_CREDENTIALS"
    client.assert_not_called()


def test_unsupported_and_empty_batches_do_not_invoke_actor():
    runner = Mock(spec=ApifyActorRunner)
    runner.run = AsyncMock()
    scraper = HarvestApiLinkedInScraper(runner)

    assert asyncio.run(scraper.execute([])) == []
    result = asyncio.run(scraper.execute([ScrapeTarget(uuid4(), "https://linkedin.com/jobs/view/123")]))[0]
    assert result.error_code == "UNSUPPORTED_URL"
    runner.run.assert_not_awaited()
