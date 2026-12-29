"""The calendar rules, pure and in the pipeline (docs/spec.md section 5)."""

from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from pathlib import Path

import pytest
from pipeline_fakes import Factory

from content_factory.pipeline.ports import DraftState, DraftStatus
from content_factory.pipeline.publishing_calendar import (
    LocalTime,
    PublishingCalendar,
    PublishingRules,
    SentDraft,
    SerialQueue,
    Slot,
    Waiting,
)
from content_factory.pipeline.publishing_gate import PublishingGate
from content_factory.production.ports import PlanReached, StepFailed
from content_factory.serials import Serials
from content_factory.settings import Secret
from content_factory.storage.records import (
    NewDecision,
    NewEpisode,
    NewSerial,
    NewStepRun,
)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A time in January 2030; the tests' clock starts on the 1st at 0:00."""
    return datetime(2030, 1, day, hour, minute, tzinfo=UTC)


def calendar(limit: int = 5, zone: tzinfo = UTC) -> PublishingCalendar:
    return PublishingCalendar(PublishingRules(18, limit), LocalTime(zone))


def slot(
    now: datetime,
    approved_at: datetime,
    drafts: tuple[SentDraft, ...] = (),
    *,
    rules: PublishingCalendar | None = None,
    serials: tuple[SerialQueue, ...] = (),
) -> Slot:
    waiting = Waiting(serial_id=2, number=2, approved_at=approved_at)
    return (rules or calendar()).slot(waiting, now=now, drafts=drafts, serials=serials)


def draft(when: datetime, episode: int = 1, confirmed: bool = False) -> SentDraft:
    return SentDraft(episode, when, confirmed)


# Day and hour


def test_an_episode_approved_in_the_morning_waits_for_the_hour() -> None:
    assert slot(at(1, 17, 59), at(1, 10)) == Slot(now=False, at=at(1, 18))
    assert slot(at(1, 18), at(1, 10)) == Slot(now=True)


def test_an_episode_approved_in_the_evening_goes_at_once() -> None:
    assert slot(at(1, 20), at(1, 20)) == Slot(now=True)
    assert slot(at(1, 1), at(1, 1)) == Slot(now=False, at=at(1, 18))


def test_an_overdue_episode_goes_at_once() -> None:
    assert slot(at(4, 9), at(1, 10), (draft(at(2, 18)),)) == Slot(now=True)


def test_yesterdays_draft_means_nothing_is_overdue() -> None:
    drafts = (draft(at(1, 18)),)

    assert slot(at(2, 0, 1), at(1, 18), drafts) == Slot(now=False, at=at(2, 18))


def test_todays_draft_uses_up_the_day() -> None:
    drafts = (draft(at(1, 0, 5)),)

    assert slot(at(1, 23), at(1, 10), drafts) == Slot(now=False, at=at(2, 18))


# The limit


def test_the_limit_holds_until_a_draft_is_confirmed_or_a_day_old() -> None:
    rules = calendar(limit=2)
    # Two drafts of the day before, both under a day old at 18:00.
    drafts = (draft(at(1, 19), 1), draft(at(1, 20), 2))

    held = slot(at(2, 18), at(1, 10), drafts, rules=rules)
    confirmed = (draft(at(1, 19), 1, confirmed=True), draft(at(1, 20), 2))

    assert held == Slot(now=False, at=at(2, 19))
    assert slot(at(2, 18), at(1, 10), confirmed, rules=rules) == Slot(now=True)
    assert slot(at(2, 19), at(1, 10), drafts, rules=rules) == Slot(now=True)


def test_an_episode_counts_once_towards_the_limit() -> None:
    drafts = (draft(at(1, 19), 1), draft(at(1, 20), 1))

    assert slot(at(2, 18), at(1, 10), drafts, rules=calendar(limit=2)).now


def test_the_time_of_the_limit_still_follows_the_hour() -> None:
    drafts = (draft(at(1, 23), 1),)

    # The place is free at 23:00 on the 2nd, after that day's hour.
    held = slot(at(2, 10), at(2, 9), drafts, rules=calendar(limit=1))

    assert held == Slot(now=False, at=at(2, 23))


# Order


@pytest.mark.parametrize(
    ("older", "allowed"),
    [
        (SerialQueue(1, paused=False, approved=()), False),
        (SerialQueue(1, paused=True, approved=(1,)), False),
        (SerialQueue(1, paused=True, approved=()), True),
    ],
)
def test_an_older_serial_goes_first_unless_paused_with_nothing(
    older: SerialQueue, allowed: bool
) -> None:
    held = slot(at(1, 20), at(1, 10), serials=(older,))

    assert held == Slot(now=allowed)


def test_within_a_serial_episodes_go_by_number() -> None:
    own = SerialQueue(2, paused=False, approved=(1, 2))

    assert slot(at(1, 20), at(1, 10), serials=(own,)) == Slot(now=False)


def test_a_newer_serial_holds_nothing_back() -> None:
    newer = SerialQueue(3, paused=False, approved=(1,))

    assert slot(at(1, 20), at(1, 10), serials=(newer,)).now


def test_an_approved_earlier_episode_of_a_paused_serial_may_go(
    database: Secret, tmp_path: Path
) -> None:
    factory = Factory(database, tmp_path)
    with factory.open_store() as store:
        serial = store.serials.add(NewSerial(slug="fox", status="production"))
        first = store.episodes.add(
            NewEpisode(serial_id=serial.id, number=1, status="approved")
        )
        second = store.episodes.add(
            NewEpisode(serial_id=serial.id, number=2, status="production")
        )
        store.decisions.open(
            NewDecision(
                kind="escalation",
                subject="fox",
                reason="stuck",
                serial_id=serial.id,
                episode_id=second.id,
            )
        )
    gate = PublishingGate(factory.open_store, Serials(factory.open_store), calendar())
    run = NewStepRun(
        step="publishing", round=1, serial_id=serial.id, episode_id=first.id
    )

    assert gate.slot(run, at(1, 20)).now


# Time zones


class SpringForward(tzinfo):
    """One hour ahead, and two from 2:00 on 31 March 2030."""

    _CHANGE = datetime(2030, 3, 31, 1)  # in UTC

    def utcoffset(self, when: datetime | None) -> timedelta:
        assert when is not None
        summer = when.replace(tzinfo=None) >= self._CHANGE + timedelta(hours=2)
        return timedelta(hours=2 if summer else 1)

    def dst(self, when: datetime | None) -> timedelta:
        return self.utcoffset(when) - timedelta(hours=1)

    def tzname(self, when: datetime | None) -> str:
        return "made up"

    def fromutc(self, when: datetime) -> datetime:
        summer = when.replace(tzinfo=None) >= self._CHANGE
        return when + timedelta(hours=2 if summer else 1)


@pytest.mark.parametrize(
    ("day", "utc_hour"), [(date(2030, 3, 30), 17), (date(2030, 4, 1), 16)]
)
def test_the_hour_is_right_around_a_clock_change(day: date, utc_hour: int) -> None:
    zone = SpringForward()
    hour = datetime(day.year, day.month, day.day, utc_hour, tzinfo=UTC)
    approved = hour - timedelta(hours=5)

    held = slot(hour - timedelta(minutes=1), approved, rules=calendar(zone=zone))

    assert held == Slot(now=False, at=hour)
    assert slot(hour, approved, rules=calendar(zone=zone)).now


def test_the_next_day_after_a_clock_change_starts_at_the_local_hour() -> None:
    before = datetime(2030, 3, 30, 18, tzinfo=timezone(timedelta(hours=1)))

    held = slot(before, before, (draft(before),), rules=calendar(zone=SpringForward()))

    assert held == Slot(now=False, at=datetime(2030, 3, 31, 16, tzinfo=UTC))


# In the pipeline, with the fake publisher


@pytest.fixture
def factory(database: Secret, tmp_path: Path) -> Factory:
    return Factory(database, tmp_path)


def drafts_sent(factory: Factory) -> int:
    return factory.world.count("send_draft")


def test_the_run_returns_the_hour_and_sends_then(factory: Factory) -> None:
    factory.clock.now = at(1, 10)
    factory.approve_vision()

    assert factory.run_once() == at(1, 18)
    factory.clock.now = at(1, 17, 59)
    assert factory.run_once() == at(1, 18)
    assert drafts_sent(factory) == 0
    factory.clock.now = at(1, 18)
    factory.run_once()

    assert drafts_sent(factory) == 1


def test_after_days_off_one_overdue_draft_is_sent(factory: Factory) -> None:
    factory.clock.now = at(1, 10)
    factory.approve_vision()
    factory.run_once()
    factory.clock.now = at(4, 9)

    # The next episode is finished at 9:00 and waits until the next day.
    assert factory.run_once() == at(5, 18)
    assert drafts_sent(factory) == 1


def test_after_a_draft_the_next_one_is_not_sent_at_midnight(factory: Factory) -> None:
    factory.clock.now = at(1, 18)
    factory.approve_vision()
    assert factory.run_once() == at(2, 18)
    factory.clock.now = at(2, 0, 1)

    assert factory.run_once() == at(2, 18)
    assert drafts_sent(factory) == 1


def test_a_draft_treated_as_sent_is_dated_by_the_clock(factory: Factory) -> None:
    factory.world.answers["find_draft"] = [DraftStatus(DraftState.UNKNOWN)]
    factory.clock.now = at(1, 18)
    factory.approve_vision()
    factory.run_once()
    factory.clock.now = at(3, 9)
    factory.answer()
    factory.run_once()

    with factory.open_store() as store:
        first = store.publications.list_all()[0]
    assert first.draft_sent_at == at(3, 9)


def held_and_working(factory: Factory, until: datetime) -> datetime | None:
    """Two open serials: fox waits for its slot, owl has other work.

    owl starts while fox is paused, then waits for the plan until `until`.
    """
    factory.clock.now = at(1, 10)
    factory.world.answers["write:ep-01"] = [
        StepFailed("no"),
        PlanReached("limit", at(1, 10, 30), None),
        None,  # fox, once answered
        PlanReached("limit", until, None),
    ]
    factory.approve_vision()
    factory.run_once()
    factory.submit("owl")
    factory.run_once()
    factory.answer(about="owl")
    factory.run_once()
    factory.answer(about="fox")
    factory.clock.now = at(1, 11)
    return factory.run_once()


def test_work_goes_on_while_an_episode_waits_for_its_slot(factory: Factory) -> None:
    held_and_working(factory, at(1, 12))

    calls = factory.world.calls()
    assert calls[-1] == "write:ep-01"  # owl's, after fox's whole episode
    assert "post:ep-01" in calls
    assert factory.open_decisions() == []
    assert factory.statuses()[2][0] == "approved"
    with factory.open_store() as store:
        fox = store.serials.get_by_slug("fox")
        assert fox is not None
        steps = [run.step for run in store.step_runs.list_for_serial(fox.id)]
    assert "publishing" not in steps


@pytest.mark.parametrize(
    ("plan", "earlier"), [(at(1, 12), at(1, 12)), (at(1, 19), at(1, 18))]
)
def test_the_run_returns_the_earlier_of_the_two_waits(
    factory: Factory, plan: datetime, earlier: datetime
) -> None:
    assert held_and_working(factory, plan) == earlier
