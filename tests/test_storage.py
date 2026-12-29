import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import psycopg
import pytest

from content_factory.errors import StorageError
from content_factory.settings import Secret
from content_factory.storage import records
from content_factory.storage.postgres import open_store
from content_factory.storage.records import (
    DEFAULT_CHANNEL,
    Answer,
    Episode,
    NewAgentRun,
    NewDecision,
    NewEpisode,
    NewPublication,
    NewSerial,
    NewStepRun,
    NewUsage,
    Serial,
)
from content_factory.storage.repositories import Store


def add_serial(store: Store, slug: str = "fox", **more: Any) -> Serial:
    return store.serials.add(NewSerial(slug=slug, status="vision", **more))


def add_episode(store: Store, serial: Serial, number: int = 1) -> Episode:
    return store.episodes.add(
        NewEpisode(serial_id=serial.id, number=number, status="pending")
    )


def new_usage(request_id: str, **changes: Any) -> NewUsage:
    usage = NewUsage(
        provider="elevenlabs",
        request_id=request_id,
        requested_at=datetime.now(UTC),
        key="key",
        estimate=10,
    )
    return replace(usage, **changes)


def is_utc(*times: datetime | None) -> bool:
    return all(each is not None and each.utcoffset() == timedelta(0) for each in times)


def test_serials(database: Secret) -> None:
    with open_store(database) as store:
        first = add_serial(store, "fox")
        second = add_serial(store, "owl", channel_id="other", design_id="ink")

    with open_store(database) as store:
        assert store.serials.get_by_slug("fox") == first
        assert store.serials.get_by_slug("nothing") is None
        assert store.serials.list_all() == [first, second]
        assert (first.channel_id, first.design_id) == (DEFAULT_CHANNEL, None)
        assert (second.channel_id, second.design_id) == ("other", "ink")
        assert is_utc(first.created_at, first.updated_at)

        store.serials.change_status(first.id, "production")
        store.serials.set_design(first.id, "paper")

    with open_store(database) as store:
        changed = store.serials.get_by_slug("fox")
        assert changed is not None
        assert (changed.status, changed.design_id) == ("production", "paper")
        assert changed.updated_at > first.updated_at
        assert changed.created_at == first.created_at


def test_episodes(database: Secret) -> None:
    with open_store(database) as store:
        serial = add_serial(store)
        second = add_episode(store, serial, 2)
        first = add_episode(store, serial, 1)

    with open_store(database) as store:
        assert store.episodes.get(serial.id, 2) == second
        assert store.episodes.get(serial.id, 3) is None
        assert store.episodes.list_for_serial(serial.id) == [first, second]
        changed = store.episodes.change_status(first.id, "approved")

    with open_store(database) as store:
        assert store.episodes.get(serial.id, 1) == changed
        assert changed.status == "approved"
        assert is_utc(changed.created_at, changed.updated_at)


def test_step_runs(database: Secret) -> None:
    with open_store(database) as store:
        serial = add_serial(store)
        episode = add_episode(store, serial)
        idea = store.step_runs.start(NewStepRun(step="idea", round=1))
        vision = store.step_runs.start(
            NewStepRun(step="vision", round=1, serial_id=serial.id)
        )
        script = store.step_runs.start(
            NewStepRun(
                step="script", round=2, serial_id=serial.id, episode_id=episode.id
            )
        )

    with open_store(database) as store:
        assert store.step_runs.list_for_serial(serial.id) == [vision, script]
        assert store.step_runs.list_for_episode(episode.id) == [script]
        assert store.step_runs.list_unfinished() == [idea, vision, script]
        assert (idea.status, idea.finished_at, idea.serial_id) == (
            "running",
            None,
            None,
        )
        waiting = store.step_runs.mark_waiting(idea.id, "plan limit")

    with open_store(database) as store:
        assert store.step_runs.list_unfinished()[0] == waiting
        assert (waiting.status, waiting.waiting_reason) == ("waiting", "plan limit")
        resumed = store.step_runs.resume(idea.id)
        assert (resumed.status, resumed.waiting_reason) == ("running", None)
        done = store.step_runs.finish(vision.id, "succeeded")
        failed = store.step_runs.finish(script.id, "failed")

    with open_store(database) as store:
        assert store.step_runs.list_unfinished() == [resumed]
        assert store.step_runs.list_for_serial(serial.id) == [done, failed]
        assert (done.status, failed.status) == ("succeeded", "failed")
        assert is_utc(done.started_at, done.finished_at)


def test_agent_runs(database: Secret) -> None:
    run = NewAgentRun(
        started_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=2))),
        role="script-writer",
        attempt=1,
        model="haiku",
        duration_seconds=1.5,
        outcome="success",
        usage={"input_tokens": 3},
        model_usage={"haiku": {"costUSD": 0.1}},
    )
    with open_store(database) as store:
        step = store.step_runs.start(NewStepRun(step="script", round=1))
        added = store.agent_runs.add(replace(run, step_run_id=step.id))
        empty = store.agent_runs.add(
            replace(run, step_run_id=step.id, usage=None, model_usage=None)
        )
        store.agent_runs.add(run)  # outside any step run

    with open_store(database) as store:
        assert store.agent_runs.list_for_step_run(step.id) == [added, empty]
        assert added.started_at == run.started_at
        assert is_utc(added.started_at)
        assert (added.usage, added.model_usage) == (run.usage, run.model_usage)
        assert (empty.usage, empty.model_usage) == (None, None)
    with psycopg.connect(database.get_secret_value()) as connection:
        # SQL NULL, not the JSON value null.
        assert connection.execute(
            "SELECT count(*) FROM agent_runs WHERE usage IS NULL"
        ).fetchone() == (1,)


def test_decisions(database: Secret) -> None:
    with open_store(database) as store:
        serial = add_serial(store)
        design = store.decisions.open(
            NewDecision(kind="approval", subject="design", reason="it is new")
        )
        stuck = store.decisions.open(
            NewDecision(
                kind="escalation",
                subject="episode 1",
                reason="three rounds",
                material="serials/fox/episodes/ep-01/script.md",
                serial_id=serial.id,
            )
        )

    with open_store(database) as store:
        assert store.decisions.get(design.id) == design
        assert store.decisions.get(10_000) is None
        assert store.decisions.list_open() == [design, stuck]
        assert store.decisions.list_open_for_serial(serial.id) == [stuck]
        assert (design.answer, design.answered_via, design.answered_at) == (
            None,
            None,
            None,
        )
        result = store.decisions.answer(
            stuck.id,
            Answer(answer="request_changes", answered_via="ui", instructions="shorter"),
        )

    with open_store(database) as store:
        assert result.recorded
        assert store.decisions.get(stuck.id) == result.decision
        assert store.decisions.list_open() == [design]
        assert store.decisions.list_open_for_serial(serial.id) == []
        assert result.decision.instructions == "shorter"
        assert is_utc(result.decision.created_at, result.decision.answered_at)

        later = store.decisions.answer(
            stuck.id, Answer(answer="approve", answered_via="telegram")
        )
        assert not later.recorded
        assert later.decision == result.decision


def test_the_first_of_two_answers_at_once_wins(database: Secret) -> None:
    with open_store(database) as store:
        decision = store.decisions.open(
            NewDecision(kind="approval", subject="vision", reason="ready")
        )
    second: list[records.AnswerResult] = []

    def answer_from_telegram() -> None:
        with open_store(database) as store:
            second.append(
                store.decisions.answer(
                    decision.id, Answer(answer="reject", answered_via="telegram")
                )
            )

    other = threading.Thread(target=answer_from_telegram)
    with open_store(database) as store:
        first = store.decisions.answer(
            decision.id, Answer(answer="approve", answered_via="ui")
        )
        other.start()
        wait_until_blocked(database)

    other.join()
    assert first.recorded
    assert not second[0].recorded
    assert second[0].decision == first.decision
    with open_store(database) as store:
        assert store.decisions.get(decision.id) == first.decision


def wait_until_blocked(database: Secret) -> None:
    """Until a connection to this database waits for a lock."""
    with psycopg.connect(database.get_secret_value(), autocommit=True) as connection:
        deadline = time.monotonic() + 20
        while connection.execute(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND wait_event_type = 'Lock'"
        ).fetchone() == (0,):
            assert time.monotonic() < deadline, "the second answer never waited"
            time.sleep(0.05)


def test_usage(database: Secret) -> None:
    with open_store(database) as store:
        added = store.usage.record(new_usage("a"))

    with open_store(database) as store:
        assert store.usage.find("elevenlabs", "a") == added
        assert store.usage.find("other", "a") is None
        assert (added.outcome, added.credits) == (None, None)
        done = store.usage.record_outcome("elevenlabs", "a", "bought", 7)

    with open_store(database) as store:
        assert store.usage.find("elevenlabs", "a") == done
        assert (done.outcome, done.credits) == ("bought", 7)
        assert is_utc(done.requested_at)
        with pytest.raises(StorageError, match="without an outcome"):
            store.usage.record_outcome("elevenlabs", "a", "rejected", 0)
        assert store.usage.find("elevenlabs", "a") == done


def test_month_credits(database: Secret) -> None:
    now = datetime.now(UTC)
    month = datetime(now.year, now.month, 1, tzinfo=UTC)
    with open_store(database) as store:
        assert store.usage.month_credits("elevenlabs") == 0
        usage = store.usage
        usage.record(new_usage("first instant", requested_at=month, estimate=1))
        usage.record(
            new_usage(
                "previous month",
                requested_at=month - timedelta(microseconds=1),
                estimate=2,
            )
        )
        usage.record(new_usage("open", estimate=4, channel_id="other"))
        usage.record(new_usage("free", estimate=8))
        usage.record_outcome("elevenlabs", "free", "rejected", 0)
        usage.record(new_usage("paid", estimate=16))
        usage.record_outcome("elevenlabs", "paid", "bought", 32)
        usage.record(new_usage("else", provider="other", estimate=64))
        usage.record(
            new_usage("future", requested_at=month + timedelta(days=40), estimate=128)
        )

    with open_store(database) as store:
        assert store.usage.month_credits("elevenlabs") == 1 + 4 + 32


def test_publications(database: Secret) -> None:
    with open_store(database) as store:
        episode = add_episode(store, add_serial(store))
        tiktok = store.publications.record_draft(
            NewPublication(episode_id=episode.id, platform="tiktok")
        )
        youtube = store.publications.record_draft(
            NewPublication(
                episode_id=episode.id, platform="youtube", postiz_post_id="p1"
            )
        )

    with open_store(database) as store:
        assert store.publications.get_for_episode(episode.id) == [tiktok, youtube]
        assert store.publications.list_unpublished() == [tiktok, youtube]
        assert (tiktok.published_at, tiktok.postiz_post_id) == (None, None)
        published = store.publications.confirm_published(tiktok.id)

    with open_store(database) as store:
        assert store.publications.list_unpublished() == [youtube]
        assert store.publications.confirm_published(tiktok.id) == published
        assert is_utc(published.draft_sent_at, published.published_at)


@pytest.mark.own_database
def test_times_are_utc_whatever_the_server_is_set_to(database: Secret) -> None:
    with psycopg.connect(database.get_secret_value(), autocommit=True) as connection:
        name = connection.info.dbname
        connection.execute(
            psycopg.sql.SQL("ALTER DATABASE {} SET timezone = 'Asia/Tokyo'").format(
                psycopg.sql.Identifier(name)
            )
        )
    now = datetime.now(UTC)
    with open_store(database) as store:
        serial = add_serial(store)
        assert is_utc(serial.created_at)
        assert abs(serial.created_at - now) < timedelta(minutes=5)
        month = datetime(now.year, now.month, 1, tzinfo=UTC)
        store.usage.record(new_usage("a", requested_at=month))
        assert store.usage.month_credits("elevenlabs") == 10


def test_an_exception_rolls_the_block_back(database: Secret) -> None:
    with pytest.raises(KeyError), open_store(database) as store:
        add_serial(store)
        store.usage.record(new_usage("a"))
        raise KeyError("stop")

    with open_store(database) as store:
        assert store.serials.list_all() == []
        assert store.usage.find("elevenlabs", "a") is None


def test_a_refused_change_that_is_caught_keeps_the_others(database: Secret) -> None:
    with open_store(database) as store:
        add_serial(store, "fox")
        with pytest.raises(StorageError):
            add_serial(store, "fox")
        add_serial(store, "owl")

    with open_store(database) as store:
        assert [each.slug for each in store.serials.list_all()] == ["fox", "owl"]
