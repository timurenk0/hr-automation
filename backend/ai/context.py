from collections.abc import Callable
from copy import deepcopy
import math
from typing import Any
from uuid import UUID

from anyio.to_thread import run_sync
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai.schemas import CandidateContext, CandidateScrapedProfile
from pdf.exceptions import PDFNotFoundError, translate_database_error
from pdf.repository import PDFRepository
from scraper.repository import ScrapeResultRepository
from scraper.url_classifier import classify_url


# Current GitHub results wrap user/repos in profile or repository data in
# mentioned_repo. Older saved profiles can have professional fields directly
# under profile. Keep their original paths so existing quotes remain verifiable.
_GITHUB_PROFILE_FIELDS = frozenset({
    "user", "repos", "name", "username", "bio", "company", "blog", "skills",
    "projects", "experience", "education",
})
_REPOSITORY_FIELDS = frozenset({
    "name", "description", "language", "languages", "topics", "readme",
    "url", "html_url", "technologies",
})
_LINKEDIN_FIELDS = frozenset({
    "headline", "about", "summary", "industry", "location", "experience", "education",
    "profileTopEducation", "skills", "certifications", "projects", "courses", "languages",
    "publications", "honorsAndAwards", "volunteering", "volunteerExperience",
    "organizations", "receivedRecommendations", "yearsOfExperience",
})
_PROFESSIONAL_FIELDS = _REPOSITORY_FIELDS | _LINKEDIN_FIELDS | frozenset({
    "username", "title", "position", "bio", "company", "companyName", "blog",
    "employmentType", "startDate", "endDate", "duration", "isCurrent", "positions",
    "year", "month", "day", "text", "school", "schoolName", "institution", "degree",
    "degreeName", "fieldOfStudy", "activities", "activitiesAndSocieties", "proficiency",
    "level", "issuer", "issuingOrganization", "issueDate", "expirationDate", "credentialUrl",
    "projectUrl", "associatedWith", "publisher", "publicationDate", "organization", "role",
    "relationship", "recommendation", "cause",
})
_NUMBER_FIELDS = frozenset({"year", "month", "day", "yearsOfExperience"})


def _select_fields(payload: object, fields: frozenset[str]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    selected = {}
    for key in sorted(payload.keys() & fields):
        value = _select_value(payload[key], key)
        if value is not None:
            selected[key] = value
    return selected


def _select_value(value: object, field: str) -> Any:
    if isinstance(value, str):
        # Do not rewrite excerpts or truncate professional descriptions/READMEs.
        return value if value.strip() else None
    if isinstance(value, bool):
        return value if field == "isCurrent" else None
    if isinstance(value, (int, float)):
        finite = isinstance(value, int) or math.isfinite(value)
        return value if field in _NUMBER_FIELDS and finite else None
    if isinstance(value, dict):
        if field == "languages":
            # GitHub language names are dynamic keys with numeric byte counts.
            # Keep names as evidence; do not accept arbitrary nested objects here.
            languages = {}
            for key in sorted(key for key in value if isinstance(key, str)):
                amount = value[key]
                if not key.strip() or isinstance(amount, bool) or not isinstance(amount, (int, float)):
                    continue
                if amount >= 0 and (isinstance(amount, int) or math.isfinite(amount)):
                    languages[key] = amount
            return languages or None
        return _select_fields(value, _PROFESSIONAL_FIELDS) or None
    if isinstance(value, list):
        items = [_select_value(item, "") for item in value]
        return [item for item in items if item is not None] or None
    return None


def prepare_candidate_context(original: CandidateContext) -> CandidateContext:
    """Project professional evidence for model input, hashing, and new snapshots."""
    context = CandidateContext.model_validate(original.model_dump())
    # Preserve rejection of invalid JSON before filtering can hide it or turn
    # nonfinite numbers into null. All returned data is independent of the input.
    context.to_json()
    identifiers = [profile.link_id for profile in context.scraped_profiles]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Candidate profile source IDs must be unique")

    profiles = []
    for profile in sorted(context.scraped_profiles, key=lambda item: (item.url, item.link_id)):
        classification = classify_url(profile.url)
        if classification is None or profile.provider not in {None, classification.provider}:
            continue
        if classification.kind == "github_profile":
            selected = _select_fields(profile.data.get("profile"), _GITHUB_PROFILE_FIELDS)
            data = {"profile": selected} if selected else {}
        elif classification.kind == "github_repository":
            selected = _select_fields(profile.data.get("mentioned_repo"), _REPOSITORY_FIELDS)
            data = {"mentioned_repo": selected} if selected else {}
        else:
            data = _select_fields(profile.data, _LINKEDIN_FIELDS)
        # Even an empty successful source keeps its UUID and provenance. It does
        # not count as usable candidate evidence when the PDF is also empty.
        profiles.append(profile.model_copy(update={"data": data}))

    return CandidateContext(
        document_id=context.document_id, pdf_text=context.pdf_text.strip(), scraped_profiles=profiles,
    )


class CandidateContextBuilder:
    """Materialize PDF text and selected saved evidence without external requests."""

    def __init__(
        self, session_factory: Callable[[], Session], *,
        pdf_repository_factory: Callable[[Session], PDFRepository] = PDFRepository,
        result_repository_factory: Callable[[Session], ScrapeResultRepository] = ScrapeResultRepository,
    ):
        self._sessions = session_factory
        self._pdfs = pdf_repository_factory
        self._results = result_repository_factory

    async def build_async(self, document_id: UUID) -> CandidateContext:
        """Keep session creation, reads, and cleanup together off the event loop."""
        return await run_sync(self.build, document_id)

    def build(self, document_id: UUID) -> CandidateContext:
        """Read one document and batch-load its saved outcomes in a local session."""
        try:
            with self._sessions() as session:
                document = self._pdfs(session).get_by_id(document_id)
                if document is None:
                    raise PDFNotFoundError()

                # get_by_id already eagerly loads links. Sort by the original URL
                # and UUID instead of depending on relationship/database row order.
                links = sorted(document.links, key=lambda link: (link.url, link.id))
                saved = {
                    row.link_id: row
                    for row in self._results(session).get_by_link_ids([link.id for link in links])
                }
                profiles = []
                for link in links:
                    result = saved.get(link.id)
                    # A non-null successful timestamp identifies retained success.
                    # Failed first attempts and missing/malformed payloads are excluded;
                    # an empty dictionary can still be a valid successful payload.
                    if result is None or result.scraped_at is None or not isinstance(result.data, dict):
                        continue

                    classification = classify_url(link.url)
                    if classification is None:
                        continue
                    if result.provider is not None and result.provider != classification.provider:
                        continue

                    # Preserve stored provenance. A skipped attempt may have cleared
                    # provider while retaining successful data; report null, not a guess.
                    profiles.append(CandidateScrapedProfile.model_validate({
                        "link_id": link.id, "url": link.url, "provider": result.provider,
                        "scraped_at": result.scraped_at, "data": deepcopy(result.data),
                        "freshness": {
                            "latest_attempt_status": result.status,
                            "attempted_at": result.attempted_at,
                            "uses_retained_success": result.status != "succeeded",
                        },
                    }))

                return prepare_candidate_context(CandidateContext(
                    document_id=document.id, pdf_text=document.content.strip(),
                    scraped_profiles=profiles,
                ))
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error
