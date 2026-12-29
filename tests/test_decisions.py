import logging
import sys
import threading
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import psycopg
import pytest
from concurrency import overlapping

from content_factory.decisions import DecisionService
from content_factory.errors import InstructionsError, MaterialError
from content_factory.notifiers import Notifier
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.records import (
    Answer,
    AnswerResult,
    Decision,
    NewDecision,
    NewEpisode,
    NewSerial,
    Verdict,
)

if sys.platform == "win32":
    import _winapi

APPROVAL = NewDecision(kind="approval", subject="vision", reason="ready")


@dataclass
class Recorder:
    """A notifier that keeps what it was told, and reads what is stored then."""

    database: Secret
    calls: list[tuple[str, int]] = field(default_factory=list)
    stored: list[Decision | None] = field(default_factory=list)

    def new(self, decision: Decision) -> None:
        self._record("new", decision)

    def repeated(self, decision: Decision) -> None:
        self._record("repeated", decision)

    def settled(self, decision: Decision) -> None:
        self._record("settled", decision)

    def _record(self, event: str, decision: Decision) -> None:
        self.calls.append((event, decision.id))
        # A second connection: it sees only what is committed.
        with open_store(self.database) as store:
            self.stored.append(store.decisions.get(decision.id))


class Failing(Recorder):
    def _record(self, event: str, decision: Decision) -> None:
        super()._record(event, decision)
        raise ConnectionError("https://api.example/bot123:TOKEN/send")


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


@pytest.fixture
def first(database: Secret) -> Recorder:
    return Recorder(database)


@pytest.fixture
def second(database: Secret) -> Recorder:
    return Recorder(database)


def service(database: Secret, data_dir: Path, *notifiers: Notifier) -> DecisionService:
    return DecisionService(partial(open_store, database), data_dir, notifiers)


def stored(database: Secret, decision_id: int) -> Decision:
    with open_store(database) as store:
        decision = store.decisions.get(decision_id)
    assert decision is not None
    return decision


def all_decisions(database: Secret) -> list[Decision]:
    with open_store(database) as store:
        return store.decisions.list_open()


def run_sql(database: Secret, statement: str) -> None:
    with psycopg.connect(database.get_secret_value(), autocommit=True) as connection:
        connection.execute(statement.encode())


def refuse_saving_asked_at(database: Secret, decision_id: int) -> None:
    run_sql(
        database,
        "CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION 'refused'; END $$; "
        "CREATE TRIGGER refuse BEFORE UPDATE OF asked_at ON decisions "
        f"FOR EACH ROW WHEN (old.id = {decision_id}) EXECUTE FUNCTION refuse()",
    )


def age_asked_at(database: Secret, age: str) -> None:
    run_sql(database, f"UPDATE decisions SET asked_at = now() - interval '{age}'")


def test_opening_saves_and_announces_each_decision(
    database: Secret, data_dir: Path, first: Recorder, second: Recorder
) -> None:
    decisions = service(database, data_dir, first, second)
    with open_store(database) as store:
        serial = store.serials.add(NewSerial(slug="fox", status="production"))
        episode = store.episodes.add(
            NewEpisode(serial_id=serial.id, number=1, status="production")
        )

    approval = decisions.open(APPROVAL)
    escalation = decisions.open(
        NewDecision(
            kind="escalation",
            subject="episode 1",
            reason="three rounds",
            material="serials/fox/script.md",
            serial_id=serial.id,
            episode_id=episode.id,
        )
    )

    assert (approval.kind, approval.subject, approval.reason, approval.material) == (
        "approval",
        "vision",
        "ready",
        None,
    )
    assert (escalation.subject, escalation.reason, escalation.material) == (
        "episode 1",
        "three rounds",
        "serials/fox/script.md",
    )
    assert all_decisions(database) == [approval, escalation]
    for notifier in (first, second):
        assert notifier.calls == [("new", approval.id), ("new", escalation.id)]
        # Saved before the call.
        assert [each.id for each in notifier.stored if each] == [
            approval.id,
            escalation.id,
        ]
    assert approval.asked_at is not None


def test_the_answer_is_saved_before_it_is_announced(
    database: Secret, data_dir: Path, first: Recorder
) -> None:
    decisions = service(database, data_dir, first)
    opened = decisions.open(APPROVAL)
    result = decisions.answer(
        opened.id, Answer(answer="approve", answered_via="telegram")
    )

    assert first.calls[-1] == ("settled", opened.id)
    assert first.stored[-1] == result.decision
    assert result.decision.answer == "approve"


def test_of_two_answers_at_once_only_one_is_recorded_and_announced(
    database: Secret, data_dir: Path, first: Recorder, second: Recorder
) -> None:
    opened = service(database, data_dir).open(APPROVAL)
    late: list[AnswerResult] = []

    def answer_from_telegram() -> None:
        answer = Answer(answer="reject", answered_via="telegram")
        late.append(
            service(database, data_dir, first, second).answer(opened.id, answer)
        )

    other = threading.Thread(target=answer_from_telegram)
    from_ui = DecisionService(
        overlapping(database, other), data_dir, [first, second]
    ).answer(opened.id, Answer(answer="approve", answered_via="ui"))
    other.join()

    assert (from_ui.recorded, late[0].recorded) == (True, False)
    assert late[0].decision == from_ui.decision
    assert (from_ui.decision.answer, from_ui.decision.answered_via) == (
        "approve",
        "ui",
    )
    assert first.calls == second.calls == [("settled", opened.id)]


def test_a_later_answer_changes_and_announces_nothing(
    database: Secret, data_dir: Path, first: Recorder
) -> None:
    decisions = service(database, data_dir, first)
    opened = decisions.open(APPROVAL)
    decisions.answer(opened.id, Answer(answer="approve", answered_via="ui"))
    kept = stored(database, opened.id)
    calls = list(first.calls)

    later = decisions.answer(
        opened.id,
        Answer(answer="request_changes", answered_via="telegram", instructions="x"),
    )

    assert not later.recorded
    assert (later.decision.answer, later.decision.answered_via) == ("approve", "ui")
    assert stored(database, opened.id) == kept
    assert first.calls == calls


@pytest.mark.parametrize("instructions", [None, "", "  "])
def test_request_changes_needs_instructions(
    instructions: str | None, database: Secret, data_dir: Path, first: Recorder
) -> None:
    decisions = service(database, data_dir, first)
    opened = decisions.open(APPROVAL)

    with pytest.raises(InstructionsError):
        decisions.answer(
            opened.id,
            Answer(
                answer="request_changes",
                answered_via="ui",
                instructions=instructions,
            ),
        )

    assert stored(database, opened.id) == opened
    assert first.calls == [("new", opened.id)]


@pytest.mark.parametrize(
    "verdict, instructions",
    [("request_changes", "shorter"), ("approve", None), ("reject", None)],
)
def test_accepted_answers(
    verdict: Verdict, instructions: str | None, database: Secret, data_dir: Path
) -> None:
    decisions = service(database, data_dir)
    opened = decisions.open(APPROVAL)
    decisions.answer(
        opened.id,
        Answer(answer=verdict, answered_via="ui", instructions=instructions),
    )

    kept = stored(database, opened.id)
    assert (kept.answer, kept.instructions) == (verdict, instructions)


@pytest.mark.parametrize(
    "material",
    [
        "/x",
        "\\x",
        "C:\\x",
        "C:/x",
        "C:x",
        "\\\\host\\share\\x",
        "//host/share/x",
        "",
        "  ",
        ".",
        "a/..",
        "..",
        "../x",
        "..\\x",
        "a/../../x",
        "a\0b",
        "link/x",
        "link",
    ],
)
def test_refused_material(
    material: str,
    database: Secret,
    data_dir: Path,
    tmp_path: Path,
    first: Recorder,
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    link_folder(data_dir / "link", outside)

    with pytest.raises(MaterialError):
        service(database, data_dir, first).open(
            NewDecision(kind="approval", subject="s", reason="r", material=material)
        )

    assert all_decisions(database) == []
    assert first.calls == []


def link_folder(link: Path, target: Path) -> None:
    # A junction needs no administrator rights; a Windows symlink does.
    if sys.platform == "win32":
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize(
    "material, kept",
    [
        ("a\\b.png", "a/b.png"),
        ("./a//b.png", "a/b.png"),
        ("a/c/../b.png", "a/b.png"),
        ("inner/b.png", "a/b.png"),
    ],
)
def test_material_is_stored_resolved_and_relative(
    material: str, kept: str, database: Secret, data_dir: Path
) -> None:
    (data_dir / "a").mkdir()
    link_folder(data_dir / "inner", data_dir / "a")

    opened = service(database, data_dir).open(
        NewDecision(kind="approval", subject="s", reason="r", material=material)
    )

    assert stored(database, opened.id).material == kept


@pytest.mark.parametrize("event", ["new", "settled"])
def test_a_failing_notifier_is_logged_and_stops_nothing(
    event: str,
    database: Secret,
    data_dir: Path,
    second: Recorder,
    caplog: pytest.LogCaptureFixture,
) -> None:
    failing = Failing(database)
    decisions = service(database, data_dir, failing, second)
    opened = decisions.open(APPROVAL)
    if event == "settled":
        caplog.clear()
        result = decisions.answer(
            opened.id, Answer(answer="approve", answered_via="ui")
        )
        assert result.recorded
        assert stored(database, opened.id) == result.decision
    else:
        assert stored(database, opened.id) == opened

    assert second.calls[-1] == (event, opened.id)
    [record] = caplog.records
    assert record.levelno == logging.ERROR
    for part in ("Failing", f"decision {opened.id}", event, "ConnectionError"):
        assert part in record.getMessage()
    assert "TOKEN" not in caplog.text
    assert record.exc_info is None


def test_repeat_asks_again_after_24_hours(
    database: Secret, data_dir: Path, first: Recorder
) -> None:
    decisions = service(database, data_dir, first)
    opened = decisions.open(APPROVAL)
    first.calls.clear()

    decisions.repeat()
    age_asked_at(database, "23 hours 59 minutes")
    decisions.repeat()
    assert first.calls == []

    age_asked_at(database, "24 hours")
    old = stored(database, opened.id).asked_at
    decisions.repeat()
    decisions.repeat()

    assert first.calls == [("repeated", opened.id)]
    new = stored(database, opened.id).asked_at
    assert old is not None and new is not None and new > old


def test_repeat_skips_answered_decisions(
    database: Secret, data_dir: Path, first: Recorder
) -> None:
    decisions = service(database, data_dir, first)
    opened = decisions.open(APPROVAL)
    decisions.answer(opened.id, Answer(answer="approve", answered_via="ui"))
    age_asked_at(database, "48 hours")
    first.calls.clear()

    decisions.repeat()

    assert first.calls == []


def test_repeat_skips_a_decision_answered_while_it_runs(
    database: Secret, data_dir: Path
) -> None:
    class AnswersTheNext(Recorder):
        def repeated(self, decision: Decision) -> None:
            super().repeated(decision)
            with open_store(self.database) as store:
                store.decisions.answer(
                    decision.id + 1, Answer(answer="approve", answered_via="ui")
                )

    notifier = AnswersTheNext(database)
    opening = service(database, data_dir)
    earlier = opening.open(APPROVAL)
    opening.open(APPROVAL)

    service(database, data_dir, notifier).repeat()

    assert notifier.calls == [("repeated", earlier.id)]


@pytest.mark.parametrize("failing", [False, True], ids=["none", "one fails"])
def test_an_undelivered_decision_stays_due(
    failing: bool,
    database: Secret,
    data_dir: Path,
    first: Recorder,
    second: Recorder,
) -> None:
    notifiers = [Failing(database), second] if failing else []
    opened = service(database, data_dir, *notifiers).open(APPROVAL)
    assert stored(database, opened.id).asked_at is None

    service(database, data_dir, *notifiers).repeat()
    assert stored(database, opened.id).asked_at is None

    service(database, data_dir, first).repeat()
    assert first.calls == [("repeated", opened.id)]
    assert stored(database, opened.id).asked_at is not None


@pytest.mark.own_database
def test_open_returns_the_decision_when_asked_at_cannot_be_saved(
    database: Secret,
    data_dir: Path,
    first: Recorder,
    caplog: pytest.LogCaptureFixture,
) -> None:
    refuse_saving_asked_at(database, 1)

    opened = service(database, data_dir, first).open(APPROVAL)

    assert all_decisions(database) == [opened]
    assert opened.asked_at is None
    [record] = caplog.records
    assert record.levelno == logging.ERROR
    assert f"decision {opened.id}" in record.getMessage()
    assert "StorageError" in record.getMessage()


@pytest.mark.own_database
def test_a_problem_with_one_decision_does_not_stop_the_repeat(
    database: Secret, data_dir: Path, first: Recorder
) -> None:
    opening = service(database, data_dir)
    broken = opening.open(APPROVAL)
    fine = opening.open(APPROVAL)
    refuse_saving_asked_at(database, broken.id)

    service(database, data_dir, first).repeat()

    assert first.calls == [("repeated", broken.id), ("repeated", fine.id)]
    assert stored(database, fine.id).asked_at is not None
