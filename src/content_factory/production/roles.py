"""The agent roles: their instructions, models and time limits."""

from dataclasses import dataclass
from importlib.resources import files

_HOUR = 3600.0


@dataclass(frozen=True)
class Role:
    name: str
    model: str
    time_limit: float  # seconds; a safety stop, not an expected duration

    def instructions(self) -> str:
        resource = files("content_factory") / "roles" / f"{self.name}.md"
        return resource.read_text(encoding="utf-8")


DIRECTOR = Role("director", "opus", _HOUR)
SCRIPT_WRITER = Role("script-writer", "opus", _HOUR)
SOUND_PRODUCER = Role("sound-producer", "sonnet", _HOUR)
ANIMATOR = Role("animator", "opus", 4 * _HOUR)
POST_PRODUCER = Role("post-producer", "sonnet", _HOUR)

ROLES = (DIRECTOR, SCRIPT_WRITER, SOUND_PRODUCER, ANIMATOR, POST_PRODUCER)
