"""The sound of every cue of an episode: planned, then found, bought and saved.

The agent only plans. Code alone reaches the web, spends and writes to the
library: library and code-made sounds, then every free search, then purchases.
"""

import json
from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from content_factory import ffmpeg
from content_factory.files import write_atomically
from content_factory.ledger import Unresolved
from content_factory.lines import CUES, Row, read_lines
from content_factory.pipeline.free_sounds import FreeSounds, FreeSoundsError
from content_factory.pipeline.ports import EpisodeBrief, UnknownPurchase
from content_factory.pipeline.sfx_plan import Cue, FindCue, LibraryCue, MadeCue
from content_factory.pipeline.sfx_planner import CuePlanner, SfxPlanner
from content_factory.pipeline.sound_library import (
    Origin,
    SoundLibrary,
    content_stem,
    made_file,
    sound_problem,
)
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import StepFailed
from content_factory.settings import SettingsError
from content_factory.sound_buying import SoundOrder


class BoughtSounds(Protocol):
    def __call__(
        self,
        data_dir: Path,
        episode: str,
        orders: Sequence[SoundOrder],
        rebuy: AbstractSet[str],
        usable: Callable[[bytes], bool],
    ) -> dict[int, bytes]:
        """As `sound_buying.buy_sounds`."""
        ...


@dataclass(frozen=True)
class _Sound:
    name: str  # in the library, and in the episode's public/sfx/
    source: str
    content: bytes


class EpisodeSounds:
    def __init__(
        self,
        planner: CuePlanner,
        data_dir: Path,
        free: FreeSounds,
        buy: BoughtSounds,
    ) -> None:
        self._library = SoundLibrary(EpisodePaths(data_dir, "", "").sound_library)
        self._planner = SfxPlanner(planner, self._library)
        self._free = free
        self._buy = buy

    def make(self, brief: EpisodeBrief, rebuy: AbstractSet[str]) -> None:
        """Put a file in public/sfx/ for every cue, then write sfx_cues.json."""
        paths = brief.paths
        cues = [row for row in read_lines(paths.lines) if row.type in CUES]
        plan = self._plan(brief, cues, rebuy)
        texts = {cue.line: cue.text for cue in cues}
        sounds: dict[int, _Sound] = {}
        finds: list[FindCue] = []
        for entry in plan:
            if isinstance(entry, FindCue):
                finds.append(entry)
            else:
                sounds[entry.row] = self._local(paths, entry, texts[entry.row])
        missing = []
        for find in finds:
            found = self._search(find, texts[find.row])
            if found is None:
                missing.append(find)
            else:
                sounds[find.row] = found
        sounds.update(self._bought(paths, missing, texts, rebuy))
        _write(paths, cues, sounds)

    def _plan(
        self, brief: EpisodeBrief, cues: Sequence[Row], rebuy: AbstractSet[str]
    ) -> Sequence[Cue]:
        if not cues:
            return ()
        make = self._planner.plan_again if rebuy else self._planner.plan
        return make(brief, cues)

    def _local(self, paths: EpisodePaths, entry: Cue, text: str) -> _Sound:
        # The planner has checked the entry's file.
        if isinstance(entry, LibraryCue):
            path = self._library.file(entry.file)
            assert path is not None
            return _Sound(entry.file, "library", path.read_bytes())
        assert isinstance(entry, MadeCue)
        path = made_file(paths.episode, entry.file)
        assert path is not None
        content = path.read_bytes()
        name = self._library.add(
            content,
            content_stem("code", content),
            path.suffix.lower(),
            Origin("code", "own", text),
        )
        return _Sound(name, "code", content)

    def _search(self, find: FindCue, text: str) -> _Sound | None:
        try:
            found = self._free.find(find.query, find.seconds)
        except (FreeSoundsError, SettingsError) as error:
            raise StepFailed(f"{_cue(find.row, text)}: {error}") from None
        if found is None:
            return None
        problem = sound_problem(found.content, ".mp3")
        if problem is not None:
            raise StepFailed(f"{_cue(find.row, text)}: the Freesound file {problem}")
        origin = Origin("freesound", "CC0", text, url=found.url)
        name = self._library.add(
            found.content, f"freesound-{found.number}", ".mp3", origin
        )
        return _Sound(name, "freesound", found.content)

    def _bought(
        self,
        paths: EpisodePaths,
        finds: Sequence[FindCue],
        texts: dict[int, str],
        rebuy: AbstractSet[str],
    ) -> dict[int, _Sound]:
        if not finds:
            return {}
        orders = [SoundOrder(find.row, find.prompt, find.seconds) for find in finds]
        try:
            # What is bought is checked with these, so they are needed first.
            ffmpeg.find_tools()
            bought = self._buy(
                paths.data_dir,
                f"{paths.slug}/{paths.episode_id}",
                orders,
                rebuy,
                lambda content: sound_problem(content, ".mp3") is None,
            )
        except Unresolved as unresolved:
            raise UnknownPurchase(unresolved.requests) from None
        except (SettingsError, ffmpeg.ToolMissingError) as error:
            raise StepFailed(str(error)) from None
        sounds = {}
        for row, content in bought.items():
            origin = Origin("elevenlabs", "elevenlabs", texts[row], ("elevenlabs",))
            name = self._library.add(
                content, content_stem("elevenlabs", content), ".mp3", origin
            )
            sounds[row] = _Sound(name, "elevenlabs", content)
        return sounds


def _cue(row: int, text: str) -> str:
    return f"rows[{row}] ({text})"


def _write(paths: EpisodePaths, cues: Sequence[Row], sounds: dict[int, _Sound]) -> None:
    for sound in sounds.values():
        write_atomically(paths.public / "sfx" / sound.name, sound.content)
    listed = [
        {
            "row": cue.line,
            "file": f"public/sfx/{sounds[cue.line].name}",
            "source": sounds[cue.line].source,
        }
        for cue in cues
    ]
    content = json.dumps(listed, ensure_ascii=False, indent=2) + "\n"
    write_atomically(paths.sfx_cues, content.encode())
