import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest

from ai.context import prepare_candidate_context
from ai.repository import hash_source_text
from ai.schemas import CandidateContext, CandidateEvaluation, CandidateScrapedProfile, ScrapedProfileFreshness
from ai.service import AIService
from tests.conftest import evaluation_stage_outputs


def source(number, url, data, provider=None):
    stamp = datetime(2026, 11, 10, tzinfo=timezone.utc)
    return CandidateScrapedProfile(
        link_id=UUID(int=number), url=url, provider=provider, data=data, scraped_at=stamp,
        freshness=ScrapedProfileFreshness(
            latest_attempt_status="failed" if provider else "skipped",
            attempted_at=stamp + timedelta(days=1), uses_retained_success=True,
        ),
    )


def representative_context():
    """Synthetic examples of supported professional fields and irrelevant metadata."""
    return CandidateContext(document_id=UUID(int=100), pdf_text="Python developer.", scraped_profiles=[
        source(1, "https://github.com/example", {"profile": {
            "user": {"username": "example", "bio": "Build Python APIs", "followers": 200,
                     "avatar_url": "https://images.example/" + "avatar" * 100},
            "repos": [{"name": "api", "description": "PostgreSQL API project", "language": "Python",
                       "topics": ["api", "postgresql"], "stars": 42,
                       "owner": {"avatar_url": "https://images.example/" + "owner" * 100}}],
        }}, "github"),
        source(2, "https://github.com/example/api", {"mentioned_repo": {
            "languages": {"Python": 12345, "SQL": 800}, "topics": ["api"],
            "readme": "# API\nBuilds Python services with PostgreSQL.\n" * 12,
            "owner": {"avatar_url": "https://images.example/" + "owner" * 100},
            "stargazers_count": 42, "node_id": "provider-internal-id",
        }}, "github"),
        source(3, "https://www.linkedin.com/in/example?trk=pdf", {
            "linkedinUrl": "https://www.linkedin.com/in/example", "firstName": "Example",
            "headline": "Python engineer", "about": "Build Python APIs", "industry": "Software",
            "location": "Berlin", "profileTopEducation": "Example University",
            "experience": [{"position": "Engineer", "companyName": "Example Ltd",
                            "company": {"name": "Example Ltd", "logo": "image" * 100},
                            "startDate": {"year": 2023, "month": 4}, "isCurrent": False,
                            "description": "Build Python APIs", "skills": ["Python", "PostgreSQL"]}],
            "education": [{"schoolName": "Example University", "degree": "MSc",
                           "fieldOfStudy": "Computer Science", "schoolLogo": "image" * 100}],
            "skills": [{"name": "Python", "endorsementsCount": 99}],
            "projects": [{"name": "api", "description": "PostgreSQL API project", "technologies": ["Python"]}],
            "certifications": [{"name": "Cloud certificate", "issuer": "Example", "issueDate": {"year": 2024}}],
            "courses": [{"name": "Distributed systems"}],
            "languages": [{"name": "English", "proficiency": "Professional"}],
            "publications": [{"title": "API design", "publisher": "Example Journal"}],
            "receivedRecommendations": [{"text": "Built reliable APIs", "author": {"picture": "image" * 100}}],
            "photo": "https://images.example/" + "photo" * 300,
            "email": "example@example.invalid", "phone": "SYNTHETIC_CONTACT",
            "tracking": {"requestId": "request" * 100}, "relatedProfiles": [{"about": "not this candidate"}],
        }),
    ])


def evaluation(link_id=None, quote="Python"):
    return CandidateEvaluation.model_validate({
        "criteria": [{
            "criterion_id": "python", "name": "Python", "description": "Use Python",
            "weight": 100, "required": True, "status": "met",
            "evidence": [{"source": "pdf" if link_id is None else "scraped_profile",
                          "link_id": link_id, "quote": quote}],
            "explanation": "Based on the supplied source.",
        }], "summary": "Evidence-based assessment.",
    })


def test_projection_matches_actual_scraper_shapes(github_profile_payload, github_repo_payload, linkedin_payload):
    raw = CandidateContext(document_id=UUID(int=100), pdf_text="Python", scraped_profiles=[
        source(1, "https://github.com/alice", github_profile_payload, "github"),
        source(2, "https://github.com/alice/project", github_repo_payload, "github"),
        source(3, "https://linkedin.com/in/alice", linkedin_payload, "linkedin_apify"),
    ])
    selected = prepare_candidate_context(raw)
    assert selected.scraped_profiles[0].data == {"profile": {
        "user": {"username": "alice", "bio": "Developer"},
        "repos": [{"name": "project", "description": "Example", "language": "Python", "topics": ["api"]}],
    }}
    assert selected.scraped_profiles[1].data == github_repo_payload
    assert selected.scraped_profiles[2].data == {
        "experience": linkedin_payload["experience"], "skills": linkedin_payload["skills"],
    }


def test_professional_fields_preserve_full_text_paths_and_provenance_without_mutation():
    raw = representative_context()
    raw.pdf_text = " \nPython\n\nInternal spacing  preserved.\t "
    before = deepcopy(raw.model_dump())
    selected = prepare_candidate_context(raw)
    assert selected.pdf_text == raw.pdf_text.strip()
    assert selected.scraped_profiles[1].data["mentioned_repo"]["readme"] == raw.scraped_profiles[1].data["mentioned_repo"]["readme"]
    linkedin = selected.scraped_profiles[2]
    for key in ["headline", "about", "industry", "location", "profileTopEducation", "projects",
                "certifications", "courses", "languages", "publications"]:
        assert linkedin.data[key] == raw.scraped_profiles[2].data[key]
    assert linkedin.data["experience"][0]["startDate"] == {"year": 2023, "month": 4}
    assert linkedin.data["experience"][0]["isCurrent"] is False
    assert linkedin.data["education"] == [{"schoolName": "Example University", "degree": "MSc", "fieldOfStudy": "Computer Science"}]
    assert linkedin.data["skills"] == [{"name": "Python"}]
    assert linkedin.data["receivedRecommendations"] == [{"text": "Built reliable APIs"}]
    assert linkedin.data["experience"][0]["company"] == {"name": "Example Ltd"}
    assert not {"photo", "linkedinUrl", "email", "phone", "tracking", "firstName", "relatedProfiles"} & linkedin.data.keys()
    for original, projected in zip(raw.scraped_profiles, selected.scraped_profiles):
        assert original.model_dump(exclude={"data"}) == projected.model_dump(exclude={"data"})
    assert linkedin.provider is None
    linkedin.data["experience"][0]["company"]["name"] = "Changed"
    assert raw.model_dump() == before


def test_older_profile_fields_remain_at_their_original_paths():
    historical = {"profile": {
        "name": "Example", "skills": ["Python"], "projects": [{"name": "API", "description": "Python APIs"}],
        "education": [{"degree": "MSc"}], "experience": [{"title": "Engineer"}],
    }}
    raw = CandidateContext(document_id=UUID(int=100), pdf_text="", scraped_profiles=[
        source(1, "https://github.com/example", historical),
    ])
    assert prepare_candidate_context(raw).scraped_profiles[0].data == historical


@pytest.mark.parametrize("data", [
    {}, {"profile": None}, {"profile": []}, {"profile": "wrong"},
    {"profile": {"repos": [None, 12, {}, {"avatar": "not evidence"}]}},
    {"tracking": {"bio": "Unrelated"}},
])
def test_malformed_or_empty_branches_keep_source_metadata_but_no_evidence(data):
    raw = CandidateContext(document_id=UUID(int=100), pdf_text="Python", scraped_profiles=[
        source(1, "https://github.com/example", data),
    ])
    selected = prepare_candidate_context(raw)
    assert len(selected.scraped_profiles) == 1
    assert selected.scraped_profiles[0].data == {}
    assert selected.scraped_profiles[0].link_id == raw.scraped_profiles[0].link_id
    assert raw.scraped_profiles[0].data == data


def test_partial_linkedin_data_filters_invalid_entries_without_losing_good_evidence():
    raw = CandidateContext(document_id=UUID(int=100), pdf_text="", scraped_profiles=[
        source(3, "https://linkedin.com/in/example", {
            "headline": "  Python engineer  ", "about": None, "summary": " \n ",
            "experience": [None, 5, {}, {"position": "Engineer", "description": [], "isCurrent": False}],
            "skills": [True, None, 123, "Python", {"name": "SQL", "image": "large"}], "education": 42,
        }),
    ])
    assert prepare_candidate_context(raw).scraped_profiles[0].data == {
        "headline": "  Python engineer  ", "experience": [{"position": "Engineer", "isCurrent": False}],
        "skills": ["Python", {"name": "SQL"}],
    }


def test_repository_language_names_are_preserved_without_malformed_map_entries():
    raw = CandidateContext(document_id=UUID(int=100), pdf_text="Python", scraped_profiles=[
        source(2, "https://github.com/example/api", {"mentioned_repo": {
            "languages": {"Python": 123, "SQL": 0, " ": 100, "invalid": {}, "flag": True,
                          "negative": -1, "text": "many bytes", 2: 100},
            "topics": ["api"],
        }}, "github"),
    ])
    assert prepare_candidate_context(raw).scraped_profiles[0].data == {"mentioned_repo": {
        "languages": {"Python": 123, "SQL": 0}, "topics": ["api"],
    }}


def test_projection_is_idempotent_and_hash_is_independent_of_source_and_key_order():
    raw = representative_context()
    selected = prepare_candidate_context(raw)
    raw.scraped_profiles.reverse()
    for profile in raw.scraped_profiles:
        profile.data = dict(reversed(list(profile.data.items())))
    rebuilt = prepare_candidate_context(raw)
    assert rebuilt.to_json() == selected.to_json()
    assert prepare_candidate_context(selected).to_json() == selected.to_json()
    assert hash_source_text(rebuilt.to_json()) == hash_source_text(selected.to_json())


def test_hash_ignores_omitted_metadata_but_tracks_professional_evidence_and_provenance():
    raw = representative_context()
    before = hash_source_text(prepare_candidate_context(raw).to_json())
    raw.scraped_profiles[0].data["profile"]["user"]["followers"] += 1
    raw.scraped_profiles[2].data["photo"] = "different media"
    assert hash_source_text(prepare_candidate_context(raw).to_json()) == before
    for field, value in [("url", "https://linkedin.com/in/another"),
                         ("scraped_at", raw.scraped_profiles[2].scraped_at + timedelta(days=1)),
                         ("data", {"headline": "Different role"})]:
        changed = raw.model_copy(deep=True)
        setattr(changed.scraped_profiles[2], field, value)
        assert hash_source_text(prepare_candidate_context(changed).to_json()) != before


@pytest.mark.parametrize("number, quote", [
    (None, "Python"), (1, "Build Python APIs"), (2, "Python"),
    (2, "Builds Python services with PostgreSQL."), (3, "MSc"), (3, "Built reliable APIs"),
])
def test_service_quotes_reference_selected_evidence_with_original_source_id(number, quote):
    raw = representative_context()
    before = raw.to_json()
    provider = Mock()
    provider.generate_structured = AsyncMock(side_effect=evaluation_stage_outputs(evaluation(UUID(int=number) if number else None, quote)))
    assert asyncio.run(AIService(provider).evaluate_candidate("Python developer", raw)).score == 100
    assert provider.generate_structured.await_count == 2
    serialized = provider.generate_structured.call_args.kwargs["input_text"].split("CANDIDATE INFORMATION:\n", 1)[1]
    assert serialized == prepare_candidate_context(raw).to_json()
    assert json.loads(serialized) == prepare_candidate_context(raw).model_dump(mode="json")
    assert raw.to_json() == before


@pytest.mark.parametrize("link_id, quote", [
    (UUID(int=3), "SYNTHETIC_CONTACT"), (UUID(int=1), "Built reliable APIs"),
    (UUID(int=999), "Python"), (None, "Kubernetes expert"),
])
def test_original_only_quotes_wrong_sources_and_job_requirements_are_not_candidate_evidence(link_id, quote):
    provider = Mock()
    provider.generate_structured = AsyncMock(side_effect=evaluation_stage_outputs(evaluation(link_id, quote)))
    with pytest.raises(ValueError, match="does not match"):
        asyncio.run(AIService(provider).evaluate_candidate("Python developer, Kubernetes expert", representative_context()))
    assert provider.generate_structured.await_count == 2
    assert "SYNTHETIC_CONTACT" not in provider.generate_structured.call_args.kwargs["input_text"]


def test_metadata_alone_is_not_usable_evidence_and_duplicate_source_ids_are_rejected():
    raw = CandidateContext(document_id=UUID(int=100), pdf_text=" \n ", scraped_profiles=[
        source(3, "https://linkedin.com/in/example", {"photo": "not evidence"}),
    ])
    provider = Mock()
    provider.generate_structured = AsyncMock(return_value=evaluation())
    with pytest.raises(ValueError, match="context cannot be empty"):
        asyncio.run(AIService(provider).evaluate_candidate("Python developer", raw))
    provider.generate_structured.assert_not_called()
    raw.scraped_profiles.append(raw.scraped_profiles[0].model_copy(deep=True))
    with pytest.raises(ValueError, match="source IDs must be unique"):
        prepare_candidate_context(raw)
