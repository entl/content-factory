"""The roles and outside services of the pipeline.

A role or service raises `StepFailed` when it cannot go on, `InvalidAgentResult`
when it gave no valid result and `PlanReached` when the Claude plan is used up.
The renderer and the video checker are those of `production.ports`.
"""

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal, Protocol

from content_factory.pipeline.casting import Cast, VoiceList
from content_factory.pipeline.sfx_plan import Cue
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import Agent, Quote, Renderer, VideoChecker
from content_factory.storage.records import IdeaOrigin


class UnknownPurchase(Exception):
    """Voice or sound requests that may or may not have been paid for."""

    def __init__(self, requests: tuple[str, ...]) -> None:
        super().__init__(f"requests with an unknown outcome: {', '.join(requests)}")
        self.requests = requests


@dataclass(frozen=True)
class IdeaBrief:
    idea: Path
    feedback: str
    origin: IdeaOrigin  # who wrote it, which limits what may read it


@dataclass(frozen=True)
class ApprovedDesign:
    """The design a vision has to use."""

    name: str


@dataclass(frozen=True)
class DesignInTheMaking:
    """The design a vision has to be written for, which does not exist yet."""

    name: str
    brief: str  # of its design job or library entry, as JSON
    untrusted: bool = False  # a researcher's words that nobody has approved


RequiredDesign = ApprovedDesign | DesignInTheMaking


@dataclass(frozen=True)
class VisionBrief:
    idea: Path
    paths: EpisodePaths  # only the serial's paths exist yet
    feedback: str
    origin: IdeaOrigin
    design: RequiredDesign | None = None  # None: the director chooses


@dataclass(frozen=True)
class EpisodeBrief:
    paths: EpisodePaths
    design: Design
    feedback: str


@dataclass(frozen=True)
class SafetyResult:
    passed: bool
    reason: str = ""


@dataclass(frozen=True)
class Vision:
    episodes: int  # 3 to 5
    design_id: str


@dataclass(frozen=True)
class ScriptReview:
    verdict: Literal["approve", "revise", "doubt"]
    feedback: str = ""


@dataclass(frozen=True)
class VideoReview:
    verdict: Literal["approve", "fix", "doubt"]
    notes: str = ""
    redo: Literal["sfx", "animation", "post_production"] | None = None  # for a fix


class AgentFactory(Protocol):
    def __call__(self, *, working_folder: Path, run_id: str) -> Agent:
        """An agent that starts in that folder and records its runs under the id."""
        ...


class SafetyChecker(Protocol):
    def check(self, brief: IdeaBrief) -> SafetyResult: ...


class Director(Protocol):
    def vision(self, brief: VisionBrief) -> Vision: ...

    def review_script(self, brief: EpisodeBrief) -> ScriptReview: ...

    def review_video(self, brief: EpisodeBrief) -> VideoReview: ...


class ScriptWriter(Protocol):
    def write(self, brief: EpisodeBrief) -> None: ...


class SoundProducer(Protocol):
    def judge_take(self, brief: EpisodeBrief) -> str | None:
        """Why one retake is needed, or None when the take is good."""
        ...

    def revise_lines(self, brief: EpisodeBrief) -> Mapping[int, str]:
        """New text for the rows a retake changes, by their index."""
        ...

    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]:
        """One entry for each sound cue."""
        ...


class Animator(Protocol):
    def animate(self, brief: EpisodeBrief) -> None: ...


class PostProducer(Protocol):
    def finish(self, brief: EpisodeBrief) -> None: ...


class VoiceService(Protocol):
    def buy(self, paths: EpisodePaths, take: int, rebuy: AbstractSet[str]) -> None:
        """Make the episode's voice files of take number `take`.

        Calling it again for the same take buys only what is missing. A request
        with an unknown outcome is reported as `UnknownPurchase` and not bought
        again, unless `rebuy` names it. Each attempt to buy has a name of its
        own, so that a permission is used up by one attempt.
        """
        ...

    def price(self, paths: EpisodePaths) -> Quote:
        """What `voice.quote_voice` says of the episode's take. It buys nothing."""
        ...


class SoundService(Protocol):
    def make(self, brief: EpisodeBrief, rebuy: AbstractSet[str]) -> None:
        """Make a sound for every cue and write sfx_cues.json.

        A bought sound is reported and repeated as `VoiceService.buy` says.
        """
        ...


class Casting(Protocol):
    def voice_list(self) -> VoiceList:
        """Raises `UnusableVoiceList`."""
        ...

    def cast(self, paths: EpisodePaths) -> Cast:
        """The serial's speakers and voices. Raises `UnusableVoiceList`."""
        ...


MAX_CAPTION_LENGTH = 2000  # of post.md; the publisher refuses a longer one


class UnknownDraft(Exception):
    """A draft that may or may not have been sent. The message says why.

    It holds nothing secret and nothing the publishing service answered.
    """


class DraftState(StrEnum):
    SENT = "sent"
    NOT_SENT = "not sent"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class DraftStatus:
    state: DraftState
    post_id: str | None = None
    reason: str = ""  # why it is unknown


class Publisher(Protocol):
    """Sends drafts, never public posts.

    What it tried to send is on record before the request goes out, so a send
    that may have happened is never answered with "not sent".
    """

    def find_draft(self, paths: EpisodePaths) -> DraftStatus:
        """Whether the episode's draft exists. It never sends one."""
        ...

    def send_draft(self, paths: EpisodePaths) -> str | None:
        """Send the draft and return the post's id once it is delivered.

        Raises `StepFailed` when certainly nothing was sent, and `UnknownDraft`
        when a draft may have been.
        """
        ...


class DesignCatalog(Protocol):
    def design(self, design_id: str) -> Design: ...


class IdeaConflict(Exception):
    """Another idea already has this slug."""


@dataclass(frozen=True)
class FoundIdea:
    slug: str
    path: str  # relative to DATA_DIR


@dataclass(frozen=True)
class SkippedFile:
    name: str
    reason: str  # never any of its content


@dataclass(frozen=True)
class IdeaScan:
    ideas: tuple[FoundIdea, ...]  # oldest first
    skipped: tuple[SkippedFile, ...]


class UnusableVision(Exception):
    """The vision cannot be used. The message names every problem."""


class BibleKeeper(Protocol):
    def check(self, slug: str, episodes: int, design_id: str) -> None:
        """Raises `UnusableVision` if no bible can be written from the vision."""
        ...

    def keep(self, slug: str, episodes: int, written_for: str, design_id: str) -> None:
        """Write the serial's bible from its vision, unless it has one.

        `written_for` is the design the vision names, and `design_id` the one the
        bible names. Raises `UnusableVision`, and then writes nothing.
        """
        ...

    def add_episode(self, paths: EpisodePaths, number: int) -> None:
        """Add what the episode establishes to the bible, unless it is there.

        Raises `StepFailed`, and then writes nothing.
        """
        ...


class IdeaInbox(Protocol):
    def save(self, slug: str, text: str) -> str:
        """Keep the idea and return its path relative to DATA_DIR.

        Saving the same text again changes nothing. Raises `IdeaConflict` rather
        than overwrite another one.
        """
        ...

    def holds(self, slug: str, text: str) -> bool:
        """Whether exactly this text is saved as the slug's idea."""
        ...

    def scan(self) -> IdeaScan:
        """The idea files there are, and those that cannot be used."""
        ...


class Clock(Protocol):
    def __call__(self) -> datetime:
        """The current time, with its time zone."""
        ...


class BetweenSteps(Protocol):
    """Work that uses the plan and is no step of an idea, such as the analysis."""

    def run_due(self) -> datetime | None:
        """Do what is due before the next step; no step runs meanwhile.

        Returns when its waiting work can resume, or None.
        """
        ...


@dataclass(frozen=True)
class Progressed:
    worked: bool  # a step ran, so there may be other work now
    resume: datetime | None = None  # when waiting work can go on


class LowPriorityWork(Protocol):
    """Work that gives way to every step of an idea, such as a design job."""

    def apply_answers(self) -> None:
        """Act on the owner's answers, also while other work is being done."""
        ...

    def run_step(self) -> Progressed:
        """Do one step; called only when there is no other work."""
        ...


@dataclass(frozen=True)
class Roles:
    safety_checker: SafetyChecker
    director: Director
    script_writer: ScriptWriter
    sound_producer: SoundProducer
    animator: Animator
    post_producer: PostProducer


@dataclass(frozen=True)
class Filming:
    """A renderer and the check of what it made."""

    renderer: Renderer
    checker: VideoChecker


@dataclass(frozen=True)
class Services:
    voice: VoiceService
    casting: Casting
    sounds: SoundService
    silent: Filming  # the animation alone
    final: Filming
    publisher: Publisher
    designs: DesignCatalog
    bibles: BibleKeeper
