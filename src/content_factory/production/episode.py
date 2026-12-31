"""An episode, its design and where their files are."""

from dataclasses import dataclass
from pathlib import Path

from content_factory.slugs import readable_slug


def policy_file(data_dir: Path) -> Path:
    return data_dir / "policy" / "content.md"


def serial_slug(idea: str) -> str:
    """The folder name of an idea's serial: the same idea, the same name."""
    return readable_slug(" ".join(idea.split()), fallback="idea")


@dataclass(frozen=True)
class EpisodePaths:
    data_dir: Path
    slug: str
    episode_id: str

    @property
    def number(self) -> int:
        return int(self.episode_id.removeprefix("ep-"))

    @property
    def serial(self) -> Path:
        return self.data_dir / "serials" / self.slug

    @property
    def episode(self) -> Path:
        return self.serial / "episodes" / self.episode_id

    @property
    def assets(self) -> Path:
        """The serial's characters, places and props, shared by its episodes."""
        return self.serial / "assets"

    @property
    def is_first_episode(self) -> bool:
        return self.episode_id == "ep-01"

    @property
    def run(self) -> Path:
        return self.episode / "run"

    @property
    def render_progress(self) -> Path:
        return self.run / "render-progress.json"

    def render_log(self, name: str) -> Path:
        return self.run / f"{name}.log"

    @property
    def vision(self) -> Path:
        return self.serial / "vision.md"

    @property
    def bible(self) -> Path:
        return self.serial / "bible.md"

    @property
    def script(self) -> Path:
        return self.episode / "script.md"

    @property
    def lines(self) -> Path:
        return self.episode / "lines.json"

    @property
    def bible_section(self) -> Path:
        return self.episode / "bible-section.md"

    @property
    def public(self) -> Path:
        return self.episode / "public"

    @property
    def sfx_cues(self) -> Path:
        return self.episode / "sfx_cues.json"

    @property
    def post(self) -> Path:
        return self.episode / "post.md"

    @property
    def video(self) -> Path:
        return self.episode / "out" / "episode.mp4"

    @property
    def check_folder(self) -> Path:
        return self.episode / "out" / "check"

    @property
    def policy(self) -> Path:
        return policy_file(self.data_dir)

    @property
    def playbook(self) -> Path:
        return self.data_dir / "memory" / "playbook"

    @property
    def lessons(self) -> Path:
        return self.data_dir / "memory" / "lessons"

    @property
    def sound_library(self) -> Path:
        return self.data_dir / "sfx"

    @property
    def voice_list(self) -> Path:
        return self.data_dir / "voices.json"


@dataclass(frozen=True)
class DemoPaths(EpisodePaths):
    """A demo episode, which lies in a folder of its own and not in a serial."""

    folder: Path

    @property
    def serial(self) -> Path:
        return self.folder.parent

    @property
    def episode(self) -> Path:
        return self.folder


@dataclass(frozen=True)
class Design:
    folder: Path
    render_command: tuple[str, ...]

    @property
    def instructions(self) -> Path:
        return self.folder / "DESIGN.md"

    @property
    def kit(self) -> Path:
        return self.folder / "kit"
