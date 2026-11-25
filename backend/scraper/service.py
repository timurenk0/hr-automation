from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
import json
from uuid import UUID

from anyio.to_thread import run_sync
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from core.exception_handlers import ApplicationError
from pdf.exceptions import PDFNotFoundError, PDFPersistenceError, translate_database_error
from pdf.repository import PDFRepository
from scraper.error_mapping import stored_error_body
from scraper.exceptions import InvalidLinkSelectionError
from scraper.models import ScrapeResult
from scraper.provider_errors import ProviderErrorCode, failed_outcome, provider_error_code
from scraper.provider_registry import ProviderRegistry
from scraper.repository import ScrapeResultRepository
from scraper.schemas import ScrapeDocumentResponse, ScrapeLinkResult, ScrapeStatus
from scraper.scraper import ProviderId, ProviderOutcome, ScrapeTarget
from scraper.url_classifier import URLClassification


@dataclass(frozen=True, slots=True)
class _LinkSnapshot:
    # Carry response data and classification across session boundaries without ORM
    # entities or deferred relationship loads during provider execution.
    result: ScrapeLinkResult
    classification: URLClassification | None


# Combine saved attempt state with the link's identity and current URL support.
# Copy payloads so detached responses do not share mutable JSON with ORM rows.
def _with_saved_result(link: ScrapeLinkResult, saved: ScrapeResult) -> ScrapeLinkResult:
    return ScrapeLinkResult(
        link_id=link.link_id, url=link.url, platform=link.platform,
        supported=link.supported, status=ScrapeStatus(saved.status),
        data=deepcopy(saved.data), error=stored_error_body(saved.error_code),
        attempted_at=saved.attempted_at, scraped_at=saved.scraped_at,
    )


# Check an identified outcome before persistence: provider ownership, controlled
# failures, and successful payloads that can be copied and stored as JSON.
def _valid_outcome(outcome: ProviderOutcome, provider: ProviderId) -> bool:
    if outcome.provider != provider:
        return False
    if outcome.status == "failed":
        return (
            outcome.data is None
            and isinstance(outcome.error_code, str)
            and outcome.error_code in set(ProviderErrorCode)
        )
    if outcome.status != "succeeded" or outcome.error_code is not None:
        return False
    if (
        not isinstance(outcome.data, dict)
        or not all(isinstance(key, str) for key in outcome.data)
    ):
        return False
    # Reject non-JSON values, nonfinite numbers, and recursive payloads before
    # they can turn an otherwise completed provider batch into a storage failure.
    try:
        json.dumps(outcome.data, allow_nan=False)
        deepcopy(outcome.data)
    except (TypeError, ValueError, RecursionError):
        return False

    return True


# Reconcile one provider response against its planned targets by link UUID.
# Return one validated outcome or controlled failure for every requested target.
def _identified_outcomes(
    provider: ProviderId, targets: list[ScrapeTarget], response: object,
) -> dict[UUID, ProviderOutcome]:
    if not isinstance(response, list):
        return {target.link_id: failed_outcome(
            target, provider, ProviderErrorCode.INVALID_PROVIDER_RESPONSE,
        ) for target in targets}

    # Ignore unexpected UUIDs. Unidentifiable records cannot be assigned by position;
    # remember their presence to explain otherwise unmatched targets as malformed.
    candidates: dict[UUID, list[ProviderOutcome]] = {target.link_id: [] for target in targets}
    malformed = False
    for outcome in response:
        if not isinstance(outcome, ProviderOutcome) or not isinstance(outcome.link_id, UUID):
            malformed = True
            continue
        if outcome.link_id in candidates:
            candidates[outcome.link_id].append(outcome)

    results = {}
    for target in targets:
        matches = candidates[target.link_id]
        # Even identical duplicate outcomes are ambiguous; never choose one silently.
        if len(matches) > 1:
            code = ProviderErrorCode.AMBIGUOUS_PROVIDER_RESULT
        elif not matches:
            code = (
                ProviderErrorCode.INVALID_PROVIDER_RESPONSE if malformed
                else ProviderErrorCode.MISSING_PROVIDER_RESULT
            )
        elif not _valid_outcome(matches[0], provider):
            code = ProviderErrorCode.INVALID_PROVIDER_RESPONSE
        else:
            results[target.link_id] = matches[0]
            continue
        results[target.link_id] = failed_outcome(target, provider, code)

    return results


class ScrapeDocumentService:
    """Coordinate detached provider work between separate database sessions."""

    # Inject reusable factories and registry; each database phase constructs its
    # repositories with a fresh session instead of keeping a session on the service.
    def __init__(
        self,
        session_factory: Callable[[], Session],
        registry: ProviderRegistry,
        *,
        pdf_repository_factory: Callable[[Session], PDFRepository] = PDFRepository,
        result_repository_factory: Callable[[Session], ScrapeResultRepository] = ScrapeResultRepository,
    ):
        self._sessions = session_factory
        self._registry = registry
        self._pdf_repository = pdf_repository_factory
        self._result_repository = result_repository_factory

    # Scrape selected saved links, optionally refreshing cached payloads, and return
    # typed results only after any new outcomes have been committed.
    async def scrape_document(
        self, document_id: UUID, link_ids: list[UUID] | None = None, refresh: bool = False,
    ) -> ScrapeDocumentResponse:
        # Finish document/selection validation and detach saved state before any
        # network call. No read session survives the return from _read.
        snapshots = await run_sync(self._read, document_id, link_ids)
        # None marks an unsupported link that must be persisted as skipped.
        # Cache hits are absent from changes, so they are never rewritten.
        changes: dict[UUID, ProviderOutcome | None] = {}
        groups: dict[ProviderId, list[ScrapeTarget]] = {}
        classifications: dict[ProviderId, URLClassification] = {}

        for snapshot in snapshots:
            link, classification = snapshot.result, snapshot.classification
            if classification is None:
                changes[link.link_id] = None
            # A failed refresh can retain an earlier successful payload. Reuse it
            # without changing the latest status/error; an empty dict is valid too.
            elif not refresh and link.data is not None and link.scraped_at is not None:
                continue
            else:
                groups.setdefault(classification.provider, []).append(
                    ScrapeTarget(link.link_id, link.url),
                )
                # Registry resolution selects an adapter by provider; adapters
                # handle individual target kinds such as GitHub profiles/repos.
                classifications[classification.provider] = classification

        # Execute one batch per provider sequentially, with no database session.
        # A group failure becomes per-link outcomes and leaves other groups intact.
        for provider, targets in groups.items():
            adapter = self._registry.resolve(classifications[provider])
            if adapter is None:
                response = [
                    failed_outcome(target, provider, ProviderErrorCode.PROVIDER_UNAVAILABLE)
                    for target in targets
                ]
            else:
                try:
                    response = await adapter.execute(targets)
                except Exception as error:
                    code = provider_error_code(error, provider)
                    response = [failed_outcome(target, provider, code) for target in targets]
            changes.update(_identified_outcomes(provider, targets, response))

        # All-cache requests and empty documents need no write session or new timestamps.
        if not changes:
            return ScrapeDocumentResponse(
                document_id=document_id, results=[snapshot.result for snapshot in snapshots],
            )

        return await run_sync(self._persist, document_id, snapshots, changes)

    # Read every link's persisted state for a document without provider execution
    # or placeholder writes for links that have never been scraped.
    async def get_document_results(self, document_id: UUID) -> ScrapeDocumentResponse:
        snapshots = await run_sync(self._read, document_id, None)

        return ScrapeDocumentResponse(
            document_id=document_id, results=[snapshot.result for snapshot in snapshots],
        )

    # Load a document's selected links and saved results into detached snapshots.
    # Reject the entire invalid selection before returning any execution plan.
    def _read(self, document_id: UUID, link_ids: list[UUID] | None) -> list[_LinkSnapshot]:
        try:
            with self._sessions() as session:
                pdfs = self._pdf_repository(session)
                if pdfs.get_by_id(document_id) is None:
                    raise PDFNotFoundError()
                links = pdfs.get_links_by_document_id(document_id)
                if link_ids is not None:
                    # Preserve explicit selection order while deduplicating. The
                    # document's own links enforce both existence and ownership.
                    identifiers = list(dict.fromkeys(link_ids))
                    available = {link.id: link for link in links}
                    if (
                        not identifiers
                        or any(identity not in available for identity in identifiers)
                    ):
                        raise InvalidLinkSelectionError()
                    links = [available[identity] for identity in identifiers]

                # Batch-load saved outcomes instead of querying once per link.
                # All-links requests retain the repository's deterministic order.
                repository = self._result_repository(session)
                saved = {
                    row.link_id: row for row in repository.get_by_link_ids([link.id for link in links])
                }
                snapshots = []
                for link in links:
                    # Support comes from validated URLs, while the public platform
                    # stays exactly as saved. Missing rows remain not_scraped.
                    classification = self._registry.classify(link.url)
                    result = ScrapeLinkResult(
                        link_id=link.id, url=link.url, platform=link.platform,
                        supported=classification is not None, status=ScrapeStatus.NOT_SCRAPED,
                    )
                    if link.id in saved:
                        result = _with_saved_result(result, saved[link.id])
                    snapshots.append(_LinkSnapshot(result, classification))

                return snapshots
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error

    # Upsert new outcomes in one fresh transaction, leaving cache hits untouched.
    # Return database-backed state, including data retained after failed refreshes.
    def _persist(
        self, document_id: UUID, snapshots: list[_LinkSnapshot],
        changes: dict[UUID, ProviderOutcome | None],
    ) -> ScrapeDocumentResponse:
        try:
            with self._sessions() as session:
                try:
                    repository = self._result_repository(session)
                    results = []
                    for snapshot in snapshots:
                        link = snapshot.result
                        if link.link_id in changes:
                            outcome = changes[link.link_id]
                            # Repository retention rules preserve any earlier
                            # successful payload for both skipped and failed attempts.
                            if outcome is None:
                                saved = repository.upsert_result(
                                    link.link_id, provider=None, status="skipped",
                                    error_code=ProviderErrorCode.UNSUPPORTED_URL,
                                )
                            else:
                                saved = repository.upsert_result(
                                    link.link_id, provider=outcome.provider, status=outcome.status,
                                    data=outcome.data, error_code=outcome.error_code,
                                )
                            link = _with_saved_result(link, saved)
                        results.append(link)
                    # Validate the response before committing, then return it only
                    # after commit succeeds so unsaved outcomes cannot look persisted.
                    response = ScrapeDocumentResponse(document_id=document_id, results=results)
                    session.commit()
                # Roll back the whole write phase if any upsert, response construction,
                # or commit fails; repositories never commit individual outcomes.
                except Exception:
                    session.rollback()
                    raise

                return response
        except SQLAlchemyError as error:
            raise translate_database_error(error) from error
        except ApplicationError:
            raise
        except Exception as error:
            raise PDFPersistenceError() from error
