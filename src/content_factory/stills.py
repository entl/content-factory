"""The stills that show a design, taken from a video of it."""

from pathlib import Path

from content_factory import ffmpeg

STILLS = 6


def extract_stills(
    tools: ffmpeg.Tools, video: Path, stream: ffmpeg.Stream, duration: float
) -> list[bytes]:
    """JPEGs from the middle of each of equal parts. Raises `ffmpeg.MediaError`."""
    return [
        ffmpeg.extract_frame(tools, video, stream, duration * (part + 0.5) / STILLS)
        for part in range(STILLS)
    ]
