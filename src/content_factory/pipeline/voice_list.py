"""`DATA_DIR/voices.json`, and the cast a serial's bible chooses from it."""

import json
from pathlib import Path
from typing import Any

from content_factory.files import UnusableText, read_text
from content_factory.lines import is_voice_id
from content_factory.pipeline.casting import Cast, UnusableVoiceList, Voice, VoiceList
from content_factory.pipeline.vision_document import bible_speakers
from content_factory.production.episode import EpisodePaths

_FORMAT = '{"<name>": {"id": "<voice ID>", "description": "<optional>"}}'


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    names = [name for name, _ in pairs]
    if len(names) != len(set(names)):
        raise ValueError("a name that is there twice")
    return dict(pairs)


def read_voice_list(path: Path) -> VoiceList:
    """Raises `UnusableVoiceList`, naming the file and what to fix."""
    try:
        document = json.loads(read_text(path), object_pairs_hook=_unique)
    except UnusableText as error:
        raise UnusableVoiceList(f"{path} {error}; write it as {_FORMAT}") from None
    except (ValueError, RecursionError):
        raise UnusableVoiceList(
            f"{path} is not valid JSON with unique names; write it as {_FORMAT}"
        ) from None
    if not isinstance(document, dict) or not document:
        raise UnusableVoiceList(f"{path} must be {_FORMAT} with at least one voice")
    return VoiceList(_voice(path, name, entry) for name, entry in document.items())


def _voice(path: Path, name: str, entry: object) -> Voice:
    where = f"{path}: voice {name!r}"
    if not name.strip() or name != name.strip():
        raise UnusableVoiceList(f"{where}: a name must not be blank or padded")
    if not isinstance(entry, dict) or not is_voice_id(entry.get("id")):
        raise UnusableVoiceList(f'{where} needs an "id" of ASCII letters and digits')
    description = entry.get("description", "")
    if not isinstance(description, str):
        raise UnusableVoiceList(f'{where}: "description" must be text')
    return Voice(name, entry["id"], description)


class SerialCasting:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def voice_list(self) -> VoiceList:
        return read_voice_list(EpisodePaths(self._data_dir, "", "").voice_list)

    def cast(self, paths: EpisodePaths) -> Cast:
        """The speakers of the serial's bible, with their voices as listed now."""
        voices = self.voice_list()
        try:
            text = read_text(paths.bible)
        except UnusableText as error:
            raise UnusableVoiceList(f"{paths.bible} {error}") from None
        speakers, problems = bible_speakers(text)
        if problems:
            raise UnusableVoiceList(f"{paths.bible}: {'; '.join(problems)}")
        return voices.cast(speakers)
