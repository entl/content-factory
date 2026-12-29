"""The reads of serials, episodes and the inbox."""

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from content_factory.api.inputs import is_episode_number, is_slug
from content_factory.api.progress import progress_of
from content_factory.api.views import (
    Board,
    DraftAttemptView,
    EpisodeDetail,
    EpisodeEntry,
    InboxIdea,
    RenderView,
    SerialDetail,
    SerialEntry,
    StepRunView,
    WorkerState,
)
from content_factory.serials import paused_among
from content_factory.storage.records import Decision, Episode, Serial, StepRun
from content_factory.storage.repositories import OpenStore

# The text of an idea by its path in DATA_DIR, or None when it is missing.
ReadIdea = Callable[[str], str | None]
# The unfinished render of a serial's episode, or None.
ReadRender = Callable[[str, int], RenderView | None]


@dataclass(frozen=True)
class _SerialWork:
    """A serial and everything stored about where it stands."""

    serial: Serial
    episodes: Sequence[Episode]
    runs: Sequence[StepRun]
    decisions: Sequence[Decision]  # open

    def entry(self, worker: WorkerState) -> SerialEntry:
        paused = {episode.id for episode in paused_among(self.episodes, self.decisions)}
        return SerialEntry(
            slug=self.serial.slug,
            status=self.serial.status,
            design_id=self.serial.design_id,
            progress=progress_of(self.runs, self.decisions, worker),
            episodes=[
                self.episode_entry(episode, worker, paused=episode.id in paused)
                for episode in self.episodes
            ],
        )

    def episode_entry(
        self, episode: Episode, worker: WorkerState, *, paused: bool
    ) -> EpisodeEntry:
        return EpisodeEntry(
            number=episode.number,
            status=episode.status,
            progress=progress_of(
                self.runs_of(episode.id),
                self.decisions_of(episode.id),
                worker,
                paused=paused,
            ),
        )

    def runs_of(self, episode_id: int | None) -> list[StepRun]:
        """Of one episode, or with None the serial's own."""
        return [run for run in self.runs if run.episode_id == episode_id]

    def decisions_of(self, episode_id: int) -> list[Decision]:
        return [each for each in self.decisions if each.episode_id == episode_id]


class BoardReader:
    def __init__(
        self,
        open_store: OpenStore,
        worker: Callable[[], WorkerState],
        read_idea: ReadIdea,
        read_render: ReadRender,
    ) -> None:
        self._open_store = open_store
        self._worker = worker
        self._read_idea = read_idea
        self._read_render = read_render

    def board(self) -> Board:
        """As many queries for many serials as for one."""
        worker = self._worker()
        with self._open_store() as store:
            serials = store.serials.list_all()
            # Before the episodes, so that every escalated one is among them.
            decisions = _by_serial(store.decisions.list_open())
            episodes = _by_serial(store.episodes.list_all())
            runs = _by_serial(store.step_runs.list_all())
        return Board(
            worker,
            [
                _SerialWork(
                    serial, episodes[serial.id], runs[serial.id], decisions[serial.id]
                ).entry(worker)
                for serial in serials
            ],
        )

    def serial(self, slug: str) -> SerialDetail | None:
        work = self._serial_work(slug)
        if work is None:
            return None
        return SerialDetail(
            serial=work.entry(self._worker()),
            step_runs=[StepRunView.of(run) for run in work.runs_of(None)],
            decisions=list(work.decisions),
        )

    def episode(self, slug: str, number: int) -> EpisodeDetail | None:
        if not is_episode_number(number):
            return None
        work = self._serial_work(slug)
        if work is None:
            return None
        episode = next((e for e in work.episodes if e.number == number), None)
        if episode is None:
            return None
        with self._open_store() as store:
            publications = store.publications.get_for_episode(episode.id)
            attempt = store.draft_attempts.latest(episode.id)
        paused = episode in paused_among(work.episodes, work.decisions)
        entry = work.episode_entry(episode, self._worker(), paused=paused)
        return EpisodeDetail(
            episode=entry,
            step_runs=[StepRunView.of(run) for run in work.runs_of(episode.id)],
            decisions=work.decisions_of(episode.id),
            publications=publications,
            draft_attempt=(
                None
                if attempt is None
                else DraftAttemptView(attempt.state, attempt.started_at)
            ),
            # Without activity, what the file says is left over from a cut-off run.
            render=(
                self._read_render(slug, number) if entry.progress.activity else None
            ),
        )

    def inbox(self) -> list[InboxIdea]:
        """Oldest first."""
        worker = self._worker()
        with self._open_store() as store:
            ideas = [idea for idea in store.ideas.list_all() if idea.status == "inbox"]
            runs = store.step_runs.list_all()
            decisions = store.decisions.list_open()
        found = []
        for idea in ideas:
            own = [run for run in runs if run.idea_id == idea.id]
            # An idea has no serial yet, so its decision names it by its step run.
            ids = {run.id for run in own}
            asked = [each for each in decisions if each.step_run_id in ids]
            found.append(
                InboxIdea(
                    slug=idea.slug,
                    text=self._read_idea(idea.path),
                    created_at=idea.created_at,
                    progress=progress_of(own, asked, worker),
                )
            )
        return found

    def _serial_work(self, slug: str) -> _SerialWork | None:
        if not is_slug(slug):
            return None
        with self._open_store() as store:
            serial = store.serials.get_by_slug(slug)
            if serial is None:
                return None
            decisions = store.decisions.list_open_for_serial(serial.id)
            return _SerialWork(
                serial,
                episodes=store.episodes.list_for_serial(serial.id),
                runs=store.step_runs.list_for_serial(serial.id),
                decisions=decisions,
            )


def _by_serial[Record: (Decision, Episode, StepRun)](
    records: Sequence[Record],
) -> defaultdict[int | None, list[Record]]:
    grouped: defaultdict[int | None, list[Record]] = defaultdict(list)
    for record in records:
        grouped[record.serial_id].append(record)
    return grouped
