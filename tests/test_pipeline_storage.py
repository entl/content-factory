"""What the database keeps the pipeline from doing."""

from collections.abc import Callable

import pytest

from content_factory.errors import StorageError
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.records import NewIdea, NewStepRun
from content_factory.storage.repositories import Store

CHANGES: dict[str, Callable[[Store], object]] = {
    "finish": lambda s: s.step_runs.finish(1, "failed", {"other": True}),
    "mark_waiting": lambda s: s.step_runs.mark_waiting(1, "later"),
    "resume": lambda s: s.step_runs.resume(1),
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_finished_step_run_cannot_be_changed(database: Secret, change: str) -> None:
    with open_store(database) as store:
        store.step_runs.start(NewStepRun(step="voice", round=1))
        finished = store.step_runs.finish(1, "succeeded", {"verdict": "done"})

    with (
        pytest.raises(StorageError, match="step run 1 that is not finished"),
        open_store(database) as store,
    ):
        CHANGES[change](store)

    with open_store(database) as store:
        assert store.step_runs.find(NewStepRun(step="voice", round=1)) == finished


@pytest.mark.parametrize(
    "work",
    [
        NewStepRun(step="voice", round=1),
        NewStepRun(step="safety_check", round=1, idea_id=1),
    ],
)
def test_the_same_work_step_and_round_runs_once(
    database: Secret, work: NewStepRun
) -> None:
    with open_store(database) as store:
        store.ideas.add(NewIdea(slug="fox", path="memory/ideas/fox.md"))
        store.step_runs.start(work)

    with (
        pytest.raises(StorageError, match="step_runs_work_key"),
        open_store(database) as store,
    ):
        store.step_runs.start(work)
