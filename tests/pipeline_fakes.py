"""Fake roles and services for the pipeline, and a factory that wires them.

The fakes keep their calls, purchases and drafts in files, so that they are
counted across processes and restarts.
"""

import json
import threading
import weakref
from collections.abc import Callable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, ClassVar

import psycopg

from content_factory.decisions import DecisionService
from content_factory.errors import StorageError
from content_factory.pipeline.bible import Bibles
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.pipeline import Pipeline
from content_factory.pipeline.ports import (
    DraftState,
    DraftStatus,
    EpisodeBrief,
    Filming,
    IdeaBrief,
    Progressed,
    Roles,
    SafetyResult,
    ScriptReview,
    Services,
    UnknownPurchase,
    VideoReview,
    Vision,
    VisionBrief,
)
from content_factory.pipeline.publishing_calendar import (
    LocalTime,
    PublishingCalendar,
    PublishingRules,
)
from content_factory.pipeline.sfx_plan import Cue
from content_factory.pipeline.vision_document import HEADINGS
from content_factory.pipeline.voice_list import SerialCasting
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import CheckResult, RenderResult
from content_factory.production.state import CheckRecord
from content_factory.settings import Secret
from content_factory.storage import postgres
from content_factory.storage.postgres import open_saver
from content_factory.storage.records import Answer, Decision, Verdict
from content_factory.storage.repositories import OpenStore, Store
from content_factory.voice import Quote


class KeptConnections:
    """`open_store` on connections that are used again.

    A new connection costs tens of milliseconds on Windows, and a run of the
    pipeline opens a store more than a hundred times. The migration check of the
    real `open_store` is left out.
    """

    _all: ClassVar["weakref.WeakSet[KeptConnections]"] = weakref.WeakSet()

    def __init__(self, database: Secret) -> None:
        self._database = database
        self._idle: list[Any] = []
        self._all.add(self)

    @classmethod
    def close_all(cls) -> None:
        """The server takes only so many, and garbage collection comes late."""
        for kept in cls._all:
            while kept._idle:
                kept._idle.pop().close()

    @contextmanager
    def __call__(self) -> Iterator[Store]:
        try:
            connection = self._idle.pop()
        except IndexError:
            connection = postgres.connect(self._database)
            connection.execute("SET TIME ZONE 'UTC'")
        try:
            with connection.transaction():
                yield postgres._PostgresStore(connection)
        except psycopg.Error as error:
            raise StorageError(
                f"database error: {error.diag.message_primary}"
            ) from None
        self._idle.append(connection)


SLUG = "fox"
VOICE_NAME = "teller"
START = datetime(2030, 1, 1, tzinfo=UTC)


class Lines:
    """An append-only file of JSON values."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def add(self, value: dict[str, Any]) -> None:
        with self._lock, self._path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(value) + "\n")

    def read(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        text = self._path.read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]


@dataclass
class Clock:
    now: datetime = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@dataclass
class World:
    """What the fakes did and what they will answer."""

    folder: Path
    # Called with "start:<name>" and "end:<name>" around every call.
    hook: Callable[[str, str], None] = lambda event, episode: None
    # By `name` or `name:episode`, used up one by one; an exception is raised,
    # another value is returned.
    answers: dict[str, list[Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log = Lines(self.folder / "calls.jsonl")
        self.purchases = Lines(self.folder / "purchases.jsonl")
        self.drafts = Lines(self.folder / "drafts.jsonl")

    def calls(self, *names: str) -> list[str]:
        """`name` or `name:episode`, in order, optionally only these names."""
        return [
            f"{each['call']}:{each['episode']}" if each["episode"] else each["call"]
            for each in self.log.read()
            if not names or each["call"] in names
        ]

    def assert_no_renders_overlapped(self) -> None:
        running = 0
        for each in self.log.read():
            if each["call"] in ("silent_render", "final_render"):
                running += 1
                assert running == 1, "two renders overlapped"
            elif each["call"] in ("silent_render_over", "final_render_over"):
                running -= 1

    def count(self, name: str) -> int:
        return len(self.calls(name))

    def call(
        self, name: str, episode: str = "", default: Any = None, **seen: Any
    ) -> Any:
        self.log.add({"call": name, "episode": episode, **seen})
        self.hook(f"start:{name}", episode)
        queued = self.answers.get(f"{name}:{episode}") or self.answers.get(name)
        answer = queued.pop(0) if queued else default
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def done(self, name: str, episode: str = "") -> None:
        self.hook(f"end:{name}", episode)


def vision_text(episodes: int = 3, design_id: str = "v6") -> str:
    """A `vision.md` in the director's format, with invented content."""
    plan = "\n\n".join(
        f"### Episode {number}\n\nPurpose and cliffhanger {number}."
        for number in range(1, episodes + 1)
    )
    bodies = {heading: f"The {heading.lower()} of a fox story." for heading in HEADINGS}
    bodies["Episodes"] = plan
    bodies["Design"] = f"The design {design_id}."
    bodies["Voices"] = f"- Narrator: {VOICE_NAME}"
    sections = (f"## {heading}\n\n{body}\n" for heading, body in bodies.items())
    return "\n".join(("# Vision\n", *sections))


def lines_text(*texts: str) -> str:
    """A valid `lines.json` with these spoken lines."""
    rows = [{"type": "VO", "speaker": "Narrator", "text": text} for text in texts]
    return json.dumps({"voices": {"Narrator": "fakeVoice"}, "rows": rows})


def write_cues(paths: EpisodePaths) -> None:
    """Valid `captions.json` and `shots.json`."""
    paths.public.mkdir(parents=True, exist_ok=True)
    captions = [{"start": 0.0, "end": 3.0, "text": "Hello."}]
    shots = [{"id": "s1", "start": 0.0, "end": 3.0}]
    (paths.public / "captions.json").write_text(json.dumps(captions), "utf-8")
    (paths.public / "shots.json").write_text(json.dumps(shots), "utf-8")


class FakeRoles:
    def __init__(self, world: World) -> None:
        self.world = world

    def all(self) -> Roles:
        return Roles(self, self, self, self, self, self)

    def check(self, brief: IdeaBrief) -> SafetyResult:
        result: SafetyResult = self.world.call(
            "safety", default=SafetyResult(True), feedback=brief.feedback
        )
        self.world.done("safety")
        return result

    def vision(self, brief: VisionBrief) -> Vision:
        design = "v6" if brief.design is None else brief.design.name
        result: Vision = self.world.call(
            "vision", default=Vision(3, design), feedback=brief.feedback
        )
        brief.paths.serial.mkdir(parents=True, exist_ok=True)
        brief.paths.vision.write_text(
            vision_text(result.episodes, result.design_id), encoding="utf-8"
        )
        self.world.done("vision")
        return result

    def _episode(self, name: str, brief: EpisodeBrief, default: Any = None) -> Any:
        episode = brief.paths.episode_id
        result = self.world.call(name, episode, default, feedback=brief.feedback)
        brief.paths.episode.mkdir(parents=True, exist_ok=True)
        return result

    def write(self, brief: EpisodeBrief) -> None:
        self._episode("write", brief)
        brief.paths.script.write_text("script", encoding="utf-8")
        brief.paths.lines.write_text(lines_text("Hello."), encoding="utf-8")
        brief.paths.bible_section.write_text("A fox appears.", encoding="utf-8")
        self.world.done("write", brief.paths.episode_id)

    def review_script(self, brief: EpisodeBrief) -> ScriptReview:
        approve = ScriptReview("approve")
        result: ScriptReview = self._episode("review_script", brief, approve)
        self.world.done("review_script", brief.paths.episode_id)
        return result

    def judge_take(self, brief: EpisodeBrief) -> str | None:
        result: str | None = self._episode("judge_take", brief)
        self.world.done("judge_take", brief.paths.episode_id)
        return result

    def revise_lines(self, brief: EpisodeBrief) -> Mapping[int, str]:
        """A tag more on the first row: a change of delivery only."""
        rows = json.loads(brief.paths.lines.read_bytes())["rows"]
        default = {0: f"[again] {rows[0]['text']}"}
        result: Mapping[int, str] = self._episode("revise_lines", brief, default)
        self.world.done("revise_lines", brief.paths.episode_id)
        return result

    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]:
        raise AssertionError("FakeSounds plans nothing")

    def animate(self, brief: EpisodeBrief) -> None:
        self._episode("animate", brief)
        write_cues(brief.paths)
        self.world.done("animate", brief.paths.episode_id)

    def finish(self, brief: EpisodeBrief) -> None:
        self._episode("post", brief)
        self.world.done("post", brief.paths.episode_id)

    def review_video(self, brief: EpisodeBrief) -> VideoReview:
        approve = VideoReview("approve")
        result: VideoReview = self._episode("review_video", brief, approve)
        self.world.done("review_video", brief.paths.episode_id)
        return result


class FakeVoice:
    """Keeps a ledger as the real voice does: a request is noted before it is sent."""

    def __init__(self, world: World) -> None:
        self.world = world

    def buy(self, paths: EpisodePaths, take: int, rebuy: AbstractSet[str]) -> None:
        episode = paths.episode_id
        self.world.call("voice", episode, take=take, rebuy=sorted(rebuy))
        key = f"{paths.slug}/{episode}/{take}"
        entries = [e for e in self.world.purchases.read() if e["take"] == key]
        if not any(entry["state"] == "bought" for entry in entries):
            sent = [e["request"] for e in entries if e["state"] == "sent"]
            if sent and sent[-1] not in rebuy:
                raise UnknownPurchase((sent[-1],))
            request = f"{key}#{len(sent) + 1}"
            entry = {"take": key, "request": request}
            self.world.purchases.add({**entry, "state": "sent"})
            self.world.hook("sent:voice", episode)
            self.world.purchases.add({**entry, "state": "bought"})
        self.world.done("voice", episode)

    def price(self, paths: EpisodePaths) -> Quote:
        """Free: every take is within the limit."""
        return Quote(frozenset(), frozenset(), 0, 0, (), 1000, 1000)


class FakeSounds:
    def __init__(self, world: World) -> None:
        self.world = world

    def make(self, brief: EpisodeBrief, rebuy: AbstractSet[str]) -> None:
        episode = brief.paths.episode_id
        self.world.call("sfx", episode, feedback=brief.feedback)
        self.world.done("sfx", episode)


class FakeRenderer:
    def __init__(self, world: World, name: str) -> None:
        self.world = world
        self.name = name

    def render(self, paths: EpisodePaths, design: Design, name: str) -> RenderResult:
        episode = paths.episode_id
        result: RenderResult = self.world.call(self.name, episode, RenderResult(True))
        paths.video.parent.mkdir(parents=True, exist_ok=True)
        paths.video.write_bytes(b"video")
        self.world.done(self.name, episode)
        self.world.log.add({"call": f"{self.name}_over", "episode": episode})
        return result

    def discard(self, paths: EpisodePaths, name: str) -> None:
        pass


class FakeChecker:
    def __init__(self, world: World, name: str) -> None:
        self.world = world
        self.name = name

    def check(self, paths: EpisodePaths) -> CheckResult:
        passed = self.world.call(self.name, paths.episode_id, True)
        self.world.done(self.name, paths.episode_id)
        status = "pass" if passed else "fail"
        return CheckResult(passed, [CheckRecord("loudness", status, -30.0, "Quiet.")])


class FakePublisher:
    def __init__(self, world: World) -> None:
        self.world = world

    def find_draft(self, paths: EpisodePaths) -> DraftStatus:
        episode = paths.episode_id
        status: DraftStatus | None = self.world.call("find_draft", episode)
        self.world.done("find_draft", episode)
        if status is not None:
            return status
        key = f"{paths.slug}/{episode}"
        if any(draft["draft"] == key for draft in self.world.drafts.read()):
            return DraftStatus(DraftState.SENT, f"post-{key}")
        return DraftStatus(DraftState.NOT_SENT)

    def send_draft(self, paths: EpisodePaths) -> str:
        episode = paths.episode_id
        self.world.call("send_draft", episode)
        key = f"{paths.slug}/{episode}"
        self.world.drafts.add({"draft": key})
        self.world.done("send_draft", episode)
        return f"post-{key}"


class FakeDesigns:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir

    def design(self, design_id: str) -> Design:
        return Design(self.data_dir / "designs" / design_id, ("render",))


class NoAnalysis:
    def run_due(self) -> datetime | None:
        return None


class NoDesigns:
    def apply_answers(self) -> None:
        pass

    def run_step(self) -> Progressed:
        return Progressed(worked=False)


class Factory:
    """A data folder, a database and the fakes; each call builds a new pipeline."""

    def __init__(
        self,
        database: Secret,
        folder: Path,
        *,
        open_store_with: OpenStore | None = None,
    ) -> None:
        self.database = database
        self.data_dir = folder / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "voices.json").write_text(
            json.dumps({VOICE_NAME: {"id": "fakeVoice"}}), encoding="utf-8"
        )
        self.world = World(folder / "world")
        self.clock = Clock()
        self.open_store: OpenStore = open_store_with or KeptConnections(database)
        self.decisions = DecisionService(self.open_store, self.data_dir, ())
        self.roles = FakeRoles(self.world)
        self.voice = FakeVoice(self.world)

    def pipeline_services(self, **changes: Any) -> Services:
        world = self.world
        services: dict[str, Any] = {
            "voice": self.voice,
            "casting": SerialCasting(self.data_dir),
            "sounds": FakeSounds(world),
            "silent": Filming(
                FakeRenderer(world, "silent_render"),
                FakeChecker(world, "silent_check"),
            ),
            "final": Filming(
                FakeRenderer(world, "final_render"),
                FakeChecker(world, "final_check"),
            ),
            "publisher": FakePublisher(world),
            "designs": FakeDesigns(self.data_dir),
            "bibles": Bibles(self.data_dir),
        }
        return Services(**{**services, **changes})

    def pipeline(self, **changes: Any) -> Pipeline:
        options: dict[str, Any] = {
            "data_dir": self.data_dir,
            "open_store": self.open_store,
            "open_saver": partial(open_saver, self.database),
            "decisions": self.decisions,
            "roles": self.roles.all(),
            "services": self.pipeline_services(),
            "inbox": IdeaFiles(self.data_dir),
            "clock": self.clock,
            "calendar": PublishingCalendar(PublishingRules(18, 5), LocalTime(UTC)),
            "between_steps": NoAnalysis(),
            "last_in_line": NoDesigns(),
        }
        return Pipeline(**{**options, **changes})

    def submit(self, slug: str = SLUG) -> None:
        self.pipeline().submit(slug, f"an idea about a {slug}")

    def run(self, **changes: Any) -> datetime | None:
        """Run over as many days as the calendar asks for, moving the clock.

        It stops at a wait for the plan.
        """
        journal = Journal(self.open_store)
        while True:
            resume = self.run_once(**changes)
            if resume is None or journal.plan_wait(self.clock()) is not None:
                return resume
            self.clock.now = resume

    def run_once(self, **changes: Any) -> datetime | None:
        """One run of the pipeline, at the clock's time."""
        return self.pipeline(**changes).run()

    def open_decisions(self) -> list[Decision]:
        with self.open_store() as store:
            return store.decisions.list_open()

    def answer(
        self, verdict: Verdict = "approve", instructions: str = "", about: str = ""
    ) -> Decision:
        """Answer the oldest open decision whose subject starts with `about`."""
        decision = next(
            each for each in self.open_decisions() if each.subject.startswith(about)
        )
        answer = Answer(
            answer=verdict, answered_via="ui", instructions=instructions or None
        )
        self.decisions.answer(decision.id, answer)
        return decision

    def approve_vision(self, slug: str = SLUG) -> None:
        """Submit an idea and take it to the start of production."""
        self.submit(slug)
        self.run()
        assert self.open_decisions()[-1].kind == "approval"
        self.answer()

    def statuses(self, slug: str = SLUG) -> tuple[str, str | None, list[str]]:
        """The idea's, the serial's and the episodes' statuses."""
        with self.open_store() as store:
            idea = store.ideas.get_by_slug(slug)
            assert idea is not None
            if idea.serial_id is None:
                return idea.status, None, []
            serial = store.serials.get_by_id(idea.serial_id)
            assert serial is not None
            episodes = store.episodes.list_for_serial(serial.id)
        return idea.status, serial.status, [episode.status for episode in episodes]

    def publications(self) -> int:
        with self.open_store() as store:
            return len(store.publications.list_unpublished())
