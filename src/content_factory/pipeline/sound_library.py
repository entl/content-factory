"""The shared sound library in `DATA_DIR/sfx`, and what may enter it."""

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from content_factory import ffmpeg
from content_factory.files import create_atomically, write_atomically
from content_factory.freesound import SOUND_LIMIT
from content_factory.production.ports import StepFailed

# By extension: the demuxer, and what the audio codec's name starts with.
_FORMATS = {".mp3": ("mp3", ("mp3",)), ".wav": ("wav", ("pcm_", "adpcm_"))}


def sound_problem(content: bytes, suffix: str) -> str | None:
    """Why these bytes are not a usable sound of that extension, or None."""
    if suffix.lower() not in _FORMATS:
        return "is not a .mp3 or .wav file"
    if not content or len(content) > SOUND_LIMIT:
        return f"is empty or over {SOUND_LIMIT} bytes"
    demuxer, codecs = _FORMATS[suffix.lower()]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, f"sound{suffix.lower()}")
        path.write_bytes(content)
        try:
            probe = ffmpeg.probe(ffmpeg.find_tools(), demuxer, path)
        except ffmpeg.ToolMissingError as error:
            raise StepFailed(str(error)) from None
        except ffmpeg.MediaError:
            return f"is not {demuxer} audio"
    if probe.audio is None or not probe.audio.codec.startswith(codecs):
        return f"is not {demuxer} audio"
    if not probe.duration > 0:
        return "has no length"
    return None


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def made_file(episode: Path, name: str) -> Path | None:
    """The regular file of that relative name in the episode folder, without links."""
    relative = Path(name)
    if relative.anchor or ".." in relative.parts or "\0" in name:
        return None
    path = episode
    for part in relative.parts:
        path = path / part
        if _is_link(path):
            return None
    return path if relative.parts and path.is_file() else None


@dataclass(frozen=True)
class Origin:
    """Where a new sound comes from, as its metadata file says."""

    source: str
    licence: str
    description: str  # the factory's own cue text
    labels: tuple[str, ...] = ()
    url: str = ""


class SoundLibrary:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def file(self, name: str) -> Path | None:
        """A regular file directly in the library, not a link."""
        if Path(name).name != name or "\0" in name:
            return None
        path = self._folder / name
        return path if path.is_file() and not _is_link(path) else None

    def add(self, content: bytes, stem: str, suffix: str, origin: Origin) -> str:
        """Save a new sound and return its name. Nothing is ever overwritten."""
        name = f"{stem}{suffix}"
        path = self._folder / name
        if not os.path.lexists(path):
            # First, so that a crash leaves no sound without its licence.
            write_atomically(self._folder / f"{name}.json", _metadata(origin))
            if create_atomically(path, content):
                return name
        if self.file(name) is None or path.read_bytes() != content:
            raise StepFailed(f"sfx/{name} already exists with other content")
        return name


def content_stem(source: str, content: bytes) -> str:
    return f"{source}-{hashlib.sha256(content).hexdigest()[:16]}"


def _metadata(origin: Origin) -> bytes:
    document = {
        "source": origin.source,
        "licence": origin.licence,
        "labels": list(origin.labels),
        "description": origin.description,
    }
    if origin.url:
        document["url"] = origin.url
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()
