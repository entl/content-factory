"""The agent roles: their instructions, models and time limits."""

from dataclasses import dataclass, replace
from importlib.resources import files

_HOUR = 3600.0


@dataclass(frozen=True)
class Role:
    name: str
    model: str
    time_limit: float  # seconds; a safety stop, not an expected duration
    reads_web: bool  # web pages, comments or other text from strangers
    max_turns: int | None = None  # of Claude; None: not limited
    folder_only: bool = False  # no web, shell or writing: it only reads its folder

    def confined_to_folder(self) -> "Role":
        return replace(self, folder_only=True)

    def instructions(self) -> str:
        resource = files("content_factory") / "roles" / f"{self.name}.md"
        return resource.read_text(encoding="utf-8")


DIRECTOR = Role("director", "opus", _HOUR, reads_web=False)
SCRIPT_WRITER = Role("script-writer", "opus", _HOUR, reads_web=False)
SOUND_PRODUCER = Role("sound-producer", "sonnet", _HOUR, reads_web=False)
ANIMATOR = Role("animator", "opus", 4 * _HOUR, reads_web=False)
POST_PRODUCER = Role("post-producer", "sonnet", _HOUR, reads_web=False)
# The idea it judges may be a stranger's text, and it has nothing to make.
SAFETY_CHECKER = Role("safety-checker", "sonnet", _HOUR / 6, reads_web=True)

RESEARCHER = Role("researcher", "sonnet", _HOUR / 2, reads_web=True)

# The design job's: the web roles have no shell, and the builder has no web.
DESIGN_SPECIFIER = Role("design-specifier", "opus", _HOUR / 2, reads_web=True)
KIT_BUILDER = Role("kit-builder", "opus", 2 * _HOUR, reads_web=False)
DESIGN_COMPARER = Role("design-comparer", "sonnet", _HOUR / 2, reads_web=True)

# The roles that make an episode.
ROLES = (DIRECTOR, SCRIPT_WRITER, SOUND_PRODUCER, ANIMATOR, POST_PRODUCER)
