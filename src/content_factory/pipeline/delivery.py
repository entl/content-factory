"""The words of a take: what a retake may change, and code's writing of it.

`run/approved-lines.json` keeps the approved words. `run/retake.json` keeps the
accepted proposal of the latest retake, so that running it again asks no agent.
"""

import json
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from content_factory.elevenlabs import AUDIO_TAG
from content_factory.errors import VoiceError
from content_factory.files import create_atomically, write_atomically
from content_factory.lines import Row, parse_lines
from content_factory.pipeline.ports import EpisodeBrief
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import InvalidAgentResult, StepFailed


def _in_word(character: str) -> bool:
    # Marks are the accents of a letter written as two characters.
    return character.isalnum() or unicodedata.category(character).startswith("M")


# Unicode counts them as punctuation, but they are read aloud.
_SPOKEN_SIGNS = "%‰&@#"


def _punctuation(character: str) -> bool:
    category = unicodedata.category(character)
    return category.startswith("P") and character not in _SPOKEN_SIGNS


def words(text: str) -> list[str]:
    """The words without audio tags and punctuation, exactly as written.

    Punctuation between two letters or digits belongs to the word.
    """
    text = AUDIO_TAG.sub(" ", text)
    kept = []
    position = 0
    while position < len(text):
        end = position
        while end < len(text) and _punctuation(text[end]):
            end += 1
        if end == position:
            kept.append(text[position])
            position += 1
            continue
        between = (
            position > 0
            and end < len(text)
            and _in_word(text[position - 1])
            and _in_word(text[end])
        )
        kept.append(text[position:end] if between else " ")
        position = end
    return "".join(kept).split()


def change_problem(approved: Sequence[Row], proposed: Sequence[Row]) -> str | None:
    """Why the proposed rows change more than the delivery, or None."""
    if len(approved) != len(proposed):
        return "the number of rows changed"
    for before, after in zip(approved, proposed, strict=True):
        where = f"rows[{before.line}]"
        fixed = (before.type, before.speaker, before.voice_id)
        if fixed != (after.type, after.speaker, after.voice_id):
            return f"{where}: the type, speaker or voice changed"
        if not before.spoken:
            if before.text != after.text:
                return f"{where}: a sound cue changed"
        elif words(before.text) != words(after.text):
            return f"{where}: the approved words changed"
    return None


class LineProposer(Protocol):
    def revise_lines(self, brief: EpisodeBrief) -> Mapping[int, str]:
        """New text for the rows to change, by their index."""
        ...


@dataclass(frozen=True)
class _Retake:
    take: int
    feedback: str
    changes: bool  # whether it says anything the voiced take does not
    document: dict[str, Any]  # of lines.json


def _encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


class Delivery:
    def __init__(self, proposer: LineProposer) -> None:
        self._proposer = proposer

    def prepare(self, brief: EpisodeBrief, take: int) -> bool:
        """Make lines.json ready for this take; False: there is nothing new to buy.

        Takes from the second on change the delivery as the feedback asks.
        """
        paths = brief.paths
        if take == 1:
            # Never replaced: later an agent may have touched lines.json.
            create_atomically(_approved_file(paths), paths.lines.read_bytes())
            return True
        retake = _saved(paths, take, brief.feedback)
        if retake is None:
            retake = self._propose(brief, take)
            write_atomically(_retake_file(paths), _encode(asdict(retake)))
        if json.loads(paths.lines.read_bytes().decode("utf-8-sig")) != retake.document:
            write_atomically(paths.lines, _encode(retake.document))
        return retake.changes

    def _propose(self, brief: EpisodeBrief, take: int) -> _Retake:
        paths = brief.paths
        try:
            approved = parse_lines(paths.lines, _approved_file(paths).read_bytes())
        except FileNotFoundError:
            raise StepFailed(f"{_approved_file(paths)} is missing") from None
        current = paths.lines.read_bytes()
        parse_lines(paths.lines, current)
        texts = self._proposer.revise_lines(brief)

        document = json.loads(current.decode("utf-8-sig"))
        for row, text in texts.items():
            if not 0 <= row < len(document["rows"]):
                raise InvalidAgentResult(f"the proposal names no row: rows[{row}]")
            document["rows"][row]["text"] = text
        try:
            proposed = parse_lines(paths.lines, _encode(document))
        except VoiceError as error:
            raise InvalidAgentResult(str(error)) from None
        problem = change_problem(approved, proposed)
        if problem is not None:
            raise InvalidAgentResult(f"the proposed lines are refused: {problem}")
        said = [row.text for row in proposed if row.spoken]
        return _Retake(take, brief.feedback, said != _voiced(paths, approved), document)


def _approved_file(paths: EpisodePaths) -> Path:
    return paths.run / "approved-lines.json"


def _retake_file(paths: EpisodePaths) -> Path:
    return paths.run / "retake.json"


def _saved(paths: EpisodePaths, take: int, feedback: str) -> _Retake | None:
    try:
        content = _retake_file(paths).read_bytes()
    except FileNotFoundError:
        return None
    retake = _Retake(**json.loads(content))
    return retake if (retake.take, retake.feedback) == (take, feedback) else None


def _voiced(paths: EpisodePaths, approved: Sequence[Row]) -> list[str]:
    """The spoken texts of the latest take that was bought."""
    try:
        timed = json.loads((paths.public / "lines_timed.json").read_bytes())
    except FileNotFoundError:
        return [row.text for row in approved if row.spoken]
    return [row["text"] for row in timed if "start" in row]
