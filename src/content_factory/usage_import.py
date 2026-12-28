"""Copy the voice ledger's requests into the usage records."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

from content_factory.ledger import Request
from content_factory.storage.records import NewUsage, UsageOutcome
from content_factory.storage.repositories import UsageRepository

PROVIDER = "elevenlabs"


@dataclass(frozen=True)
class ImportReport:
    added: int
    updated: int
    unchanged: int


def import_requests(
    requests: Mapping[str, Request], usage: UsageRepository
) -> ImportReport:
    """Add what is new and fill in outcomes. A recorded outcome stays as it is."""
    added = updated = unchanged = 0
    for request_id, request in requests.items():
        stored = usage.find(PROVIDER, request_id)
        if stored is None:
            usage.record(_new_usage(request_id, request))
            _record_outcome(usage, request_id, request)
            added += 1
        elif stored.outcome is None and request.credits is not None:
            _record_outcome(usage, request_id, request)
            updated += 1
        else:
            unchanged += 1
    return ImportReport(added, updated, unchanged)


def _new_usage(request_id: str, request: Request) -> NewUsage:
    return NewUsage(
        provider=PROVIDER,
        request_id=request_id,
        requested_at=request.time,
        key=request.key,
        estimate=request.estimate,
    )


def _record_outcome(usage: UsageRepository, request_id: str, request: Request) -> None:
    # The ledger has credits exactly when it has recorded an outcome.
    if request.credits is not None:
        outcome = cast(UsageOutcome, request.outcome)
        usage.record_outcome(PROVIDER, request_id, outcome, request.credits)
