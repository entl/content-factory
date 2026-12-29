"""When a draft may be sent (docs/spec.md section 5, "Publishing").

Pure: the time, the zone, the limits, the drafts and the serials are passed in.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo

_DRAFT_AGE = timedelta(hours=24)
_DAY = timedelta(days=1)


@dataclass(frozen=True)
class PublishingRules:
    hour: int  # drafts are not sent before this hour of the day
    max_unpublished: int  # drafts of the last 24 hours


@dataclass(frozen=True)
class LocalTime:
    """Days and hours as a clock on the wall shows them."""

    zone: tzinfo | None = None  # None: the PC's

    def date_of(self, instant: datetime) -> date:
        return instant.astimezone(self.zone).date()

    def at(self, day: date, hour: int) -> datetime:
        """The instant of that hour, in UTC."""
        wall = datetime.combine(day, time(hour))
        if self.zone is not None:
            wall = wall.replace(tzinfo=self.zone)
        return wall.astimezone(UTC)  # a time without a zone is the PC's


@dataclass(frozen=True)
class SentDraft:
    """A draft that was sent, or may have been."""

    episode_id: int
    at: datetime
    confirmed: bool  # the owner has published it


@dataclass(frozen=True)
class SerialQueue:
    """What an open serial has to send."""

    serial_id: int
    paused: bool
    approved: tuple[int, ...]  # numbers of the approved episodes that are not paused


@dataclass(frozen=True)
class Waiting:
    """An approved episode that asks for a slot."""

    serial_id: int
    number: int
    approved_at: datetime


@dataclass(frozen=True)
class Slot:
    now: bool  # the draft may be sent now
    at: datetime | None = None  # otherwise when it may, if a time is known


@dataclass(frozen=True)
class PublishingCalendar:
    rules: PublishingRules
    local: LocalTime

    def slot(
        self,
        waiting: Waiting,
        *,
        now: datetime,
        drafts: Sequence[SentDraft],
        serials: Sequence[SerialQueue],
    ) -> Slot:
        if _must_wait_for_others(waiting, serials):
            return Slot(now=False)
        start = max(now, self._below_limit_at(now, drafts))
        allowed = self._first_allowed(start, waiting.approved_at, drafts)
        return Slot(now=True) if allowed <= now else Slot(now=False, at=allowed)

    def _below_limit_at(self, now: datetime, drafts: Sequence[SentDraft]) -> datetime:
        """From when fewer unpublished drafts than the limit are young."""
        confirmed = {draft.episode_id for draft in drafts if draft.confirmed}
        latest: dict[int, datetime] = {}
        for draft in drafts:
            if draft.episode_id not in confirmed and draft.at > now - _DRAFT_AGE:
                latest[draft.episode_id] = max(
                    draft.at, latest.get(draft.episode_id, draft.at)
                )
        too_many = len(latest) - self.rules.max_unpublished + 1
        if too_many <= 0:
            return now
        return sorted(latest.values())[too_many - 1] + _DRAFT_AGE

    def _first_allowed(
        self, start: datetime, approved_at: datetime, drafts: Sequence[SentDraft]
    ) -> datetime:
        """The first instant from `start` that the day and the hour allow."""
        used = {self.local.date_of(draft.at) for draft in drafts}
        day = self.local.date_of(start)
        while day in used:
            day += _DAY
        midnight = self.local.at(day, 0)
        overdue = approved_at < midnight and day - _DAY not in used
        return max(start, midnight if overdue else self.local.at(day, self.rules.hour))


def _must_wait_for_others(waiting: Waiting, serials: Sequence[SerialQueue]) -> bool:
    """Episodes go in order, and an older serial is first unless it is paused."""
    for serial in serials:
        if serial.serial_id < waiting.serial_id:
            if not serial.paused or serial.approved:
                return True
        elif serial.serial_id == waiting.serial_id and any(
            number < waiting.number for number in serial.approved
        ):
            return True
    return False
