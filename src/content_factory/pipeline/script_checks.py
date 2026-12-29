"""What code alone can tell is wrong with a written script.

It is checked before the director runs, so that no director run is spent on it.
"""

from collections.abc import Callable
from pathlib import Path

from content_factory.errors import VoiceError
from content_factory.files import UnusableText, read_text
from content_factory.lines import read_lines
from content_factory.pipeline.bible import read_section
from content_factory.pipeline.ports import Casting, VoiceService
from content_factory.production.episode import EpisodePaths


class ScriptChecks:
    def __init__(self, voice: VoiceService, casting: Casting) -> None:
        self._voice = voice
        self._casting = casting

    def problem(self, paths: EpisodePaths) -> str | None:
        """The first thing to fix, naming its file, or None."""
        return (
            _text_problem(paths, paths.script, read_text)
            or _lines_problem(paths.lines)
            or self._casting.cast(paths).problem(read_lines(paths.lines))
            or _text_problem(paths, paths.bible_section, read_section)
            or self._price_problem(paths)
        )

    def _price_problem(self, paths: EpisodePaths) -> str | None:
        quote = self._voice.price(paths)
        if quote.take_credits <= quote.max_credits_per_take:
            return None
        return (
            f"the take needs {quote.take_credits} credits, more than the limit of "
            f"{quote.max_credits_per_take}; shorten the spoken lines"
        )


def _text_problem(
    paths: EpisodePaths, path: Path, read: Callable[[Path], str]
) -> str | None:
    try:
        read(path)
    except UnusableText as error:
        return f"{path.relative_to(paths.data_dir).as_posix()} {error}"
    return None


def _lines_problem(path: Path) -> str | None:
    try:
        read_lines(path)
    except VoiceError as error:
        return str(error)
    return None
