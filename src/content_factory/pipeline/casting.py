"""Which voices there are, and which of them each speaker of a serial has."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from content_factory.lines import Row
from content_factory.production.ports import StepFailed


class UnusableVoiceList(StepFailed):
    """The voice list or a serial's choice from it cannot be used."""


@dataclass(frozen=True)
class Voice:
    name: str
    id: str
    description: str = ""


@dataclass(frozen=True)
class Cast:
    """The serial's speakers and their voices."""

    speakers: Mapping[str, Voice]

    def problem(self, rows: Sequence[Row]) -> str | None:
        """The first spoken row that does not use the cast, or None."""
        ids = {voice.id for voice in self.speakers.values()}
        for row in rows:
            if not row.spoken:
                continue
            chosen = self.speakers.get(row.speaker)
            if chosen is not None and row.voice_id != chosen.id:
                return (
                    f"rows[{row.line}]: speaker {row.speaker} must have the voice "
                    f"{chosen.name} ({chosen.id})"
                )
            if row.voice_id not in ids:
                return (
                    f"rows[{row.line}]: speaker {row.speaker} uses a voice that no "
                    "speaker of the serial's vision has"
                )
        return None


class VoiceList:
    def __init__(self, voices: Iterable[Voice]) -> None:
        self._voices = {voice.name: voice for voice in voices}

    def problem(self, speakers: Mapping[str, str]) -> str | None:
        """What is wrong with the voice names chosen for the speakers, or None."""
        unknown = sorted(set(speakers.values()) - set(self._voices))
        if not unknown:
            return None
        return (
            f"the voice list has no voice named {', '.join(unknown)}; it has: "
            f"{', '.join(sorted(self._voices))}"
        )

    def cast(self, speakers: Mapping[str, str]) -> Cast:
        """Raises `UnusableVoiceList`."""
        problem = self.problem(speakers)
        if problem is not None:
            raise UnusableVoiceList(problem)
        return Cast({who: self._voices[name] for who, name in speakers.items()})
