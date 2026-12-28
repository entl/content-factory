"""What the database itself refuses, seen through the repositories."""

import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import cast, get_args

import psycopg
import pytest
from postgres_server import TestDatabases

from content_factory.errors import StorageError
from content_factory.settings import Secret
from content_factory.storage import records
from content_factory.storage.postgres import migrate, open_store
from content_factory.storage.records import (
    Answer,
    NewAgentRun,
    NewDecision,
    NewEpisode,
    NewPublication,
    NewSerial,
    NewStepRun,
    NewUsage,
)
from content_factory.storage.repositories import Store

AGENT_RUN = NewAgentRun(
    started_at=datetime(2026, 1, 1, tzinfo=UTC),
    role="r",
    attempt=1,
    model="m",
    duration_seconds=1.0,
    outcome="success",
)
DECISION = NewDecision(kind="approval", subject="s", reason="r")


@pytest.fixture(scope="module")
def filled(databases: TestDatabases) -> Secret:
    """Serial 1 with a published episode 1, serial 2, step run 1 and decision 1.

    Every test that uses it expects its change to be refused, so they can share it.
    """
    database = databases.create(f"refused_{uuid.uuid4().hex}")
    migrate(database)
    with open_store(database) as store:
        first = store.serials.add(NewSerial(slug="fox", status="vision"))
        store.serials.add(NewSerial(slug="owl", status="vision"))
        store.episodes.add(NewEpisode(serial_id=first.id, number=1, status="pending"))
        store.publications.record_draft(
            NewPublication(episode_id=1, platform="youtube")
        )
        store.step_runs.start(NewStepRun(step="idea", round=1))
        store.decisions.open(DECISION)
    return database


REFUSED: dict[str, Callable[[Store], object]] = {
    "duplicate slug": lambda s: s.serials.add(NewSerial(slug="fox", status="vision")),
    "slug rule": lambda s: s.serials.add(NewSerial(slug="-Fox", status="vision")),
    "slug newline": lambda s: s.serials.add(NewSerial(slug="cat\n", status="vision")),
    "duplicate episode number": lambda s: s.episodes.add(
        NewEpisode(serial_id=1, number=1, status="pending")
    ),
    "episode 0": lambda s: s.episodes.add(
        NewEpisode(serial_id=1, number=0, status="pending")
    ),
    "unknown serial status": lambda s: s.serials.change_status(
        1, cast(records.SerialStatus, "paused")
    ),
    "unknown episode status": lambda s: s.episodes.change_status(
        1, cast(records.EpisodeStatus, "paused")
    ),
    "unknown step": lambda s: s.step_runs.start(
        NewStepRun(step=cast(records.Step, "editing"), round=1)
    ),
    "round 0": lambda s: s.step_runs.start(NewStepRun(step="idea", round=0)),
    "unknown step result": lambda s: s.step_runs.finish(
        1, cast(records.StepResult, "skipped")
    ),
    "unknown agent outcome": lambda s: s.agent_runs.add(
        replace(AGENT_RUN, outcome=cast(records.AgentOutcome, "crashed"))
    ),
    "unknown decision kind": lambda s: s.decisions.open(
        replace(DECISION, kind=cast(records.DecisionKind, "question"))
    ),
    "unknown answer": lambda s: s.decisions.answer(
        1, Answer(answer=cast(records.Verdict, "maybe"), answered_via="ui")
    ),
    "unknown answer channel": lambda s: s.decisions.answer(
        1, Answer(answer="approve", answered_via=cast(records.AnswerChannel, "mail"))
    ),
    "negative estimate": lambda s: s.usage.record(
        NewUsage(
            provider="p",
            request_id="r",
            requested_at=datetime.now(UTC),
            key="k",
            estimate=-1,
        )
    ),
    "serial that is not there": lambda s: s.episodes.add(
        NewEpisode(serial_id=99, number=1, status="pending")
    ),
    "episode with the wrong serial (step run)": lambda s: s.step_runs.start(
        NewStepRun(step="script", round=1, serial_id=2, episode_id=1)
    ),
    "episode with the wrong serial (decision)": lambda s: s.decisions.open(
        replace(DECISION, serial_id=2, episode_id=1)
    ),
    "episode without its serial (step run)": lambda s: s.step_runs.start(
        NewStepRun(step="script", round=1, episode_id=1)
    ),
    "episode without its serial (decision)": lambda s: s.decisions.open(
        replace(DECISION, episode_id=1)
    ),
    "episode in another channel": lambda s: s.episodes.add(
        NewEpisode(serial_id=1, number=2, status="pending", channel_id="x")
    ),
    "step run in another channel": lambda s: s.step_runs.start(
        NewStepRun(step="vision", round=1, serial_id=1, channel_id="x")
    ),
    "agent run in another channel": lambda s: s.agent_runs.add(
        replace(AGENT_RUN, step_run_id=1, channel_id="x")
    ),
    "decision in another channel": lambda s: s.decisions.open(
        replace(DECISION, serial_id=1, channel_id="x")
    ),
    "publication in another channel": lambda s: s.publications.record_draft(
        NewPublication(episode_id=1, platform="tiktok", channel_id="x")
    ),
}


@pytest.mark.parametrize("change", REFUSED.values(), ids=REFUSED.keys())
def test_refused(filled: Secret, change: Callable[[Store], object]) -> None:
    with (
        pytest.raises(StorageError, match="database error: "),
        open_store(filled) as store,
    ):
        change(store)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE decisions SET answer = 'approve'",
        "UPDATE decisions SET answered_via = 'ui'",
        "UPDATE decisions SET answered_at = now()",
        "UPDATE decisions SET answer = 'approve', answered_via = 'ui'",
        "UPDATE decisions SET instructions = 'x'",
        "DELETE FROM serials WHERE id = 1",
        "DELETE FROM episodes",
        "INSERT INTO serials (slug, status) VALUES ('cat', 'vision')",
    ],
)
def test_refused_in_sql(filled: Secret, statement: str) -> None:
    """Partly answered decisions, deleting parents and a missing channel."""
    with (
        psycopg.connect(filled.get_secret_value()) as connection,
        pytest.raises(psycopg.errors.IntegrityError),
    ):
        connection.execute(statement.encode())


def test_every_allowed_value_is_accepted(database: Secret) -> None:
    with open_store(database) as store:
        serial = store.serials.add(NewSerial(slug="fox", status="vision"))
        for status in get_args(records.SerialStatus):
            store.serials.change_status(serial.id, status)
        episode = store.episodes.add(
            NewEpisode(serial_id=serial.id, number=1, status="pending")
        )
        for status in get_args(records.EpisodeStatus):
            store.episodes.change_status(episode.id, status)
        for step in get_args(records.Step):
            store.step_runs.start(NewStepRun(step=step, round=1))
        for number, result in enumerate(get_args(records.StepResult), start=2):
            run = store.step_runs.start(NewStepRun(step="idea", round=number))
            store.step_runs.finish(run.id, result)
        for outcome in get_args(records.AgentOutcome):
            store.agent_runs.add(replace(AGENT_RUN, outcome=outcome))
        for kind in get_args(records.DecisionKind):
            for verdict in get_args(records.Verdict):
                for via in get_args(records.AnswerChannel):
                    opened = store.decisions.open(
                        NewDecision(kind=kind, subject="s", reason="r")
                    )
                    store.decisions.answer(
                        opened.id, Answer(answer=verdict, answered_via=via)
                    )
        for outcome in get_args(records.UsageOutcome):
            store.usage.record(
                NewUsage(
                    provider="p",
                    request_id=outcome,
                    requested_at=datetime.now(UTC),
                    key="k",
                    estimate=0,
                )
            )
            store.usage.record_outcome("p", outcome, outcome, 0)


MISSING: dict[str, Callable[[Store], object]] = {
    "no serial 99": lambda s: s.serials.change_status(99, "dropped"),
    "there is no serial 99": lambda s: s.serials.set_design(99, "ink"),
    "no episode 99": lambda s: s.episodes.change_status(99, "dropped"),
    "no step run 99": lambda s: s.step_runs.mark_waiting(99, "x"),
    "step run 99": lambda s: s.step_runs.resume(99),
    "is no step run 99": lambda s: s.step_runs.finish(99, "failed"),
    "no decision 99": lambda s: s.decisions.answer(
        99, Answer(answer="approve", answered_via="ui")
    ),
    "no p request r": lambda s: s.usage.record_outcome("p", "r", "bought", 1),
    "no publication 99": lambda s: s.publications.confirm_published(99),
}


@pytest.mark.parametrize("message", MISSING)
def test_changing_what_is_not_there(database: Secret, message: str) -> None:
    with pytest.raises(StorageError, match=message), open_store(database) as store:
        MISSING[message](store)
