"""The API's reads and writes, and the pipeline acting on what they save."""

import json
import threading
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

import pytest
from pipeline_fakes import START, Factory

from content_factory.analysis.idea_rules import KeptIdea
from content_factory.analysis.idea_store import StoredIdeas
from content_factory.api.board import BoardReader
from content_factory.api.changes import Fingerprint
from content_factory.api.decisions import OwnerDecisions
from content_factory.api.design_jobs import DesignJobViews
from content_factory.api.ideas import IdeaPosting
from content_factory.api.inputs import InvalidInput
from content_factory.api.renders import RenderFiles
from content_factory.api.usage import UsageReader
from content_factory.api.usage_files import UsageFiles
from content_factory.api.views import (
    DraftAttemptView,
    Paused,
    RenderView,
    WaitingForDecision,
    WaitingStep,
    WorkerState,
)
from content_factory.design_library.library import DesignLibrary
from content_factory.design_library.picture_folder import DiskPictureFiles
from content_factory.errors import StorageError
from content_factory.pipeline.idea_designs import IdeaDesigns
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.pipeline.pipeline import PipelineBusy
from content_factory.pipeline.ports import IdeaConflict
from content_factory.pipeline.vision_choices import VisionChoices
from content_factory.pipeline.worker import work
from content_factory.production.designs import DesignFolders
from content_factory.production.episode import serial_slug
from content_factory.settings import Secret
from content_factory.storage.records import (
    Answer,
    NewDecision,
    NewDraftAttempt,
    NewEpisode,
    NewPublication,
    NewSerial,
    NewStepRun,
)
from content_factory.trends.store import TrendStore

IDEA = "A fox who\nkeeps a lighthouse"


class Api:
    """The API's objects on the pipeline's fakes."""

    def __init__(self, database: Secret, folder: Path) -> None:
        self.factory = Factory(database, folder)
        store = self.factory.open_store
        inbox = IdeaFiles(self.factory.data_dir)
        self.worker = WorkerState.RUNNING
        library = DesignLibrary(
            store,
            DesignFolders(self.factory.data_dir),
            DiskPictureFiles(self.factory.data_dir),
        )
        ideas = IdeaDesigns(inbox.read, library)
        self.board = BoardReader(
            store,
            lambda: self.worker,
            inbox.read,
            RenderFiles(self.factory.data_dir).unfinished,
            DesignJobViews(store, self.factory.clock),
            TrendStore(self.factory.data_dir).listing,
            ideas,
        )
        self.ideas = IdeaPosting(store, IdeaIntake(store, inbox))
        self.decisions = OwnerDecisions(
            store, self.factory.decisions, VisionChoices(store, library, ideas)
        )
        files = UsageFiles(self.factory.data_dir)
        self.usage = UsageReader(store, self.factory.clock, files, None)

    def work_once(self) -> None:
        """One turn of the worker's loop."""
        stop = threading.Event()
        pipeline = self.factory.pipeline()

        class Once:
            def run(self) -> datetime | None:
                stop.set()
                return pipeline.run()

        work(Once(), stop)


@pytest.fixture
def api(database: Secret, tmp_path: Path) -> Api:
    return Api(database, tmp_path)


@pytest.mark.parametrize("channel", ["ui", "telegram"])
def test_posted_idea_and_answer_reach_the_pipeline(api: Api, channel: str) -> None:
    posted = api.ideas.post(IDEA)
    api.work_once()

    (decision,) = api.decisions.list_open()
    (serial,) = api.board.board().serials
    assert serial.slug == posted.idea.slug
    assert serial.waiting == WaitingForDecision(decision.id, decision.subject)
    assert api.board.inbox() == []

    if channel == "ui":
        result = api.decisions.answer(decision.id, "approve", None)
        assert result is not None and result.recorded
    else:
        answer = Answer(answer="approve", answered_via="telegram")
        api.factory.decisions.answer(decision.id, answer)
    api.work_once()

    assert api.factory.world.count("write") >= 1
    (serial,) = api.board.board().serials
    # The fakes never stop at a question, so work goes on until the calendar holds
    # the first draft for its hour.
    assert serial.status == "production"
    assert serial.episodes[0].status == "approved"

    api.factory.clock.advance(24 * 3600)
    api.work_once()

    (serial,) = api.board.board().serials
    first = serial.episodes[0]
    assert first.status == "draft_sent"
    current = first.current_step
    assert current is not None and current.step == "publishing"


@pytest.mark.parametrize("failure", [PipelineBusy("x"), StorageError("x")])
def test_worker_runs_again_after_a_failure_that_may_pass(
    failure: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    stop = threading.Event()
    calls: list[int] = []

    class Failing:
        def run(self) -> datetime | None:
            calls.append(1)
            if len(calls) == 1:
                raise failure
            stop.set()
            return None

    work(Failing(), stop, pause=0)
    assert len(calls) == 2
    assert type(failure).__name__ in caplog.text


def test_worker_ends_on_any_other_failure() -> None:
    class Broken:
        def run(self) -> datetime | None:
            raise RuntimeError("broken")

    with pytest.raises(RuntimeError):
        work(Broken(), threading.Event(), pause=0)


def test_first_answer_counts(api: Api) -> None:
    api.ideas.post(IDEA)
    api.work_once()
    (decision,) = api.decisions.list_open()
    api.factory.decisions.answer(
        decision.id, Answer(answer="reject", answered_via="telegram")
    )
    result = api.decisions.answer(decision.id, "approve", None)
    assert result is not None and not result.recorded
    assert result.decision.answer == "reject"
    assert api.decisions.get(decision.id) == result.decision
    assert api.decisions.list_open() == []


def test_instructions(api: Api) -> None:
    api.ideas.post(IDEA)
    api.work_once()
    (decision,) = api.decisions.list_open()
    for verdict, instructions in [
        ("request_changes", None),
        ("request_changes", "  "),
        ("request_changes", "x" * 4001),
        ("request_changes", "a\0b"),
        ("approve", "more foxes"),
        ("approve", ""),
        ("perhaps", None),
    ]:
        with pytest.raises(InvalidInput):
            api.decisions.answer(decision.id, verdict, instructions)
    assert len(api.decisions.list_open()) == 1
    result = api.decisions.answer(decision.id, "request_changes", " more foxes\r\n")
    assert result is not None
    assert result.decision.instructions == "more foxes"
    assert result.decision.answered_via == "ui"


@pytest.mark.parametrize("decision_id", [0, -1, 12345, 2**63])
def test_unknown_decision(api: Api, decision_id: int) -> None:
    assert api.decisions.get(decision_id) is None
    assert api.decisions.answer(decision_id, "approve", None) is None


def test_same_idea_twice(api: Api) -> None:
    first = api.ideas.post(IDEA)
    again = api.ideas.post("  A fox   who keeps a lighthouse\r\n")
    assert first.added and not again.added
    assert again.idea.slug == first.idea.slug
    assert first.idea.slug.endswith("-p")
    (waiting,) = api.board.inbox()
    assert waiting.text == IDEA


def test_non_latin_idea_has_a_slug(api: Api) -> None:
    assert api.ideas.post("Лиса на маяке").idea.slug.startswith("idea-")


def test_other_text_saved_under_the_slug(api: Api) -> None:
    """A file without a row, as a crash leaves it."""
    slug = f"{serial_slug(IDEA)}-p"
    IdeaFiles(api.factory.data_dir).save(slug, "something else")
    with pytest.raises(IdeaConflict):
        api.ideas.post(IDEA)
    assert api.board.inbox() == []


@pytest.mark.parametrize("text", ["", " \r\n ", "x" * 4001, "a\0b", "a\ud800"])
def test_refused_idea(api: Api, text: str) -> None:
    with pytest.raises(InvalidInput):
        api.ideas.post(text)
    assert api.board.inbox() == []
    assert not (api.factory.data_dir / "memory").exists()


def test_inbox_text_of_a_missing_file(api: Api) -> None:
    slug = api.ideas.post(IDEA).idea.slug
    (api.factory.data_dir / "memory" / "ideas" / f"{slug}.md").unlink()
    (waiting,) = api.board.inbox()
    assert waiting.text is None


def test_inbox_says_who_wrote_each_idea(api: Api) -> None:
    store = api.factory.open_store
    files = IdeaFiles(api.factory.data_dir)
    researcher = StoredIdeas(store, files, IdeaIntake(store, files))
    researcher.save(KeptIdea("tide-r", "a tide"))
    api.ideas.post(IDEA)

    assert [each.origin for each in api.board.inbox()] == ["researcher", "owner"]


def test_inbox_shows_an_idea_added_as_a_file(api: Api) -> None:
    folder = api.factory.data_dir / "memory" / "ideas"
    folder.mkdir(parents=True)
    # As an editor on Windows may save it.
    (folder / "owl.md").write_bytes(b"\xef\xbb\xbfan owl")
    inbox = IdeaFiles(api.factory.data_dir)
    IdeaIntake(api.factory.open_store, inbox).pick_up()
    (waiting,) = api.board.inbox()
    assert (waiting.slug, waiting.text) == ("owl", "an owl")


def test_nothing_stored(api: Api) -> None:
    assert api.board.board().serials == []
    assert api.board.serial("fox") is None
    assert api.board.serial("Not a\0slug") is None
    assert api.board.episode("fox", 1) is None
    assert api.board.inbox() == []
    assert api.decisions.list_open() == []


def seeded(api: Api) -> None:
    """A serial with episode 1 escalated, episode 2 behind it and 3 at work."""
    with api.factory.open_store() as store:
        serial = store.serials.add(NewSerial(slug="fox", status="production"))
        episodes = [
            store.episodes.add(
                NewEpisode(serial_id=serial.id, number=n, status="production")
            )
            for n in (1, 2)
        ]
        for step in ("sfx", "animation"):
            store.step_runs.start(
                NewStepRun(
                    step=step,
                    round=1,
                    serial_id=serial.id,
                    episode_id=episodes[1].id,
                )
            )
        own = store.step_runs.start(
            NewStepRun(step="vision", round=1, serial_id=serial.id)
        )
        store.step_runs.finish(own.id, "succeeded", {"secret": "raw result"})
        store.decisions.open(
            NewDecision(
                kind="escalation",
                subject="fox episode 1: voice",
                reason="why",
                serial_id=serial.id,
                episode_id=episodes[0].id,
            )
        )
        store.publications.record_draft(
            NewPublication(episode_id=episodes[1].id, platform="tiktok")
        )


def test_activity_paused_and_details(api: Api) -> None:
    seeded(api)
    (serial,) = api.board.board().serials
    first, second = serial.episodes
    assert isinstance(first.waiting, WaitingForDecision)
    assert second.waiting == Paused()
    assert [run.step for run in second.activity] == ["sfx", "animation"]
    assert len(serial.activity) == 2
    assert serial.current_step is not None
    assert serial.current_step.step == "vision"

    detail = api.board.serial("fox")
    assert detail is not None
    assert (detail.slug, detail.episodes) == (serial.slug, serial.episodes)
    assert [run.step for run in detail.step_runs] == ["vision"]
    assert "raw result" not in str(asdict(detail))
    assert len(detail.decisions) == 1

    episode = api.board.episode("fox", 2)
    assert episode is not None
    assert (episode.number, episode.activity) == (second.number, second.activity)
    assert [each.platform for each in episode.publications] == ["tiktok"]
    assert [run.step for run in episode.step_runs] == ["sfx", "animation"]
    assert episode.decisions == []
    assert api.board.episode("fox", 3) is None
    assert api.board.episode("fox", 2**31) is None


@pytest.mark.parametrize("worker", [WorkerState.STOPPED, WorkerState.NOT_CONNECTED])
def test_no_activity_without_a_worker(api: Api, worker: WorkerState) -> None:
    seeded(api)
    api.worker = worker
    board = api.board.board()
    assert board.worker == worker
    assert board.serials[0].activity == []
    assert board.serials[0].episodes[1].activity == []
    assert board.serials[0].episodes[1].current_step is not None


def write_progress(api: Api, content: str) -> None:
    run = api.factory.data_dir / "serials" / "fox" / "episodes" / "ep-02" / "run"
    run.mkdir(parents=True, exist_ok=True)
    (run / "render-progress.json").write_text(content, encoding="utf-8")


def progress(state: str) -> str:
    return json.dumps(
        {
            "render": "silent-1",
            "state": state,
            "started_at": START.isoformat(),
            "updated_at": START.isoformat(),
            "seconds": 2.5,
            "output": "the render's log",
        }
    )


@pytest.mark.parametrize("state", ["waiting", "running"])
def test_unfinished_render(api: Api, state: Literal["waiting", "running"]) -> None:
    seeded(api)
    write_progress(api, progress(state))
    episode = api.board.episode("fox", 2)
    assert episode is not None
    assert episode.render == RenderView("silent-1", state, START, START, 2.5)
    assert "the render's log" not in str(asdict(episode))
    api.worker = WorkerState.STOPPED
    episode = api.board.episode("fox", 2)
    assert episode is not None and episode.render is None


@pytest.mark.parametrize(
    "content", [progress("succeeded"), progress("failed"), "{", "[]", "{}"]
)
def test_no_render_to_show(api: Api, content: str) -> None:
    seeded(api)
    write_progress(api, content)
    episode = api.board.episode("fox", 2)
    assert episode is not None and episode.render is None


def test_draft_attempt(api: Api) -> None:
    seeded(api)
    read = Fingerprint(api.factory.open_store, lambda: api.worker, lambda: "")
    episode = api.board.episode("fox", 1)
    assert episode is not None and episode.draft_attempt is None
    with api.factory.open_store() as store:
        serial = store.serials.get_by_slug("fox")
        assert serial is not None
        first = store.episodes.get(serial.id, 1)
        assert first is not None
        attempt = store.draft_attempts.start(
            NewDraftAttempt(episode_id=first.id, started_at=START)
        )
    before = read()
    with api.factory.open_store() as store:
        store.draft_attempts.settle(attempt.id, "unknown")
    assert read() != before
    episode = api.board.episode("fox", 1)
    assert episode is not None
    assert episode.draft_attempt == DraftAttemptView("unknown", START)


def test_plan_wait(api: Api) -> None:
    slug = api.ideas.post(IDEA).idea.slug
    until = START + timedelta(hours=1)
    with api.factory.open_store() as store:
        idea = store.ideas.get_by_slug(slug)
        assert idea is not None
        run = store.step_runs.start(
            NewStepRun(step="safety_check", round=1, idea_id=idea.id)
        )
        store.step_runs.mark_waiting(run.id, "the plan is used up", until)
    (waiting,) = api.board.inbox()
    assert waiting.waiting == WaitingStep("the plan is used up", until)
