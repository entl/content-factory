"""Measures media files with ffmpeg and ffprobe.

Files are opened with a forced demuxer and only the `file` protocol, so a
disguised playlist cannot make ffmpeg open other files or URLs.
"""

import json
import math
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


class MediaError(Exception):
    """ffmpeg or ffprobe could not read a file."""


class ToolMissingError(Exception):
    pass


@dataclass(frozen=True)
class Tools:
    ffmpeg: Path
    ffprobe: Path


@dataclass(frozen=True)
class Stream:
    index: int
    codec: str
    end: float
    width: int | None = None
    height: int | None = None
    frame_rate: float | None = None


@dataclass(frozen=True)
class Probe:
    duration: float
    video: Stream | None
    audio: Stream | None


@dataclass(frozen=True)
class Frame:
    time: float
    # The widest of the three planes' value ranges; small for a flat colour.
    spread: int


@dataclass(frozen=True)
class Picture:
    frames: list[Frame]
    # Stretches without visible change, as (start, end) in seconds.
    frozen: list[tuple[float, float]]


@dataclass(frozen=True)
class Sound:
    loudness: float | None  # LUFS; None for silence
    peak: float | None  # dBTP; None for digital silence
    # Start of the first 100 ms block whose true peak is above 0 dBTP.
    clips_at: float | None


def _find(name: str) -> Path:
    # Not shutil.which: on Windows it also searches the current directory.
    file_name = f"{name}.exe" if sys.platform == "win32" else name
    for folder in os.get_exec_path():
        path = Path(folder, file_name)
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return path
    raise ToolMissingError(f"{name} is not on PATH")


def find_tools() -> Tools:
    return Tools(_find("ffmpeg"), _find("ffprobe"))


def _run(command: list[str]) -> tuple[bytes, str]:
    result = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, check=False
    )
    errors = result.stderr.decode("utf-8", errors="replace")
    if result.returncode != 0:
        lines = errors.strip().splitlines() or ["no message"]
        # The closing line can be just "Conversion failed!", so prefer an error.
        named = [line for line in lines if "Invalid" in line or "rror" in line]
        # The last part of the line is the reason, without the path.
        reason = (named or lines)[-1].rsplit(": ", 1)[-1]
        raise MediaError(f"{Path(command[0]).stem} failed: {reason}")
    return result.stdout, errors


def _input(demuxer: str, path: Path) -> list[str]:
    url = f"file:{path.resolve()}"
    return ["-protocol_whitelist", "file", "-f", demuxer, "-i", url]


def probe(tools: Tools, demuxer: str, path: Path) -> Probe:
    entries = (
        "stream=index,codec_type,codec_name,width,height,avg_frame_rate,"
        "start_time,duration:stream_disposition=attached_pic:format=duration"
    )
    output, _ = _run(
        [
            str(tools.ffprobe),
            *["-v", "error", "-show_entries", entries, "-of", "json"],
            *_input(demuxer, path),
        ]
    )
    streams: dict[str, Stream] = {}
    try:
        data = json.loads(output.decode("utf-8", errors="replace"))
        duration = float(data["format"]["duration"])
        for stream in data["streams"]:
            kind = stream.get("codec_type")
            if kind not in ("video", "audio") or kind in streams:
                continue
            if stream.get("disposition", {}).get("attached_pic"):
                continue
            count, _, per = stream.get("avg_frame_rate", "0/0").partition("/")
            streams[kind] = Stream(
                index=stream["index"],
                codec=stream.get("codec_name", "unknown"),
                end=float(stream.get("start_time", 0)) + float(stream["duration"]),
                width=stream.get("width"),
                height=stream.get("height"),
                frame_rate=int(count) / int(per) if int(per or 0) else None,
            )
    except (KeyError, ValueError):
        raise MediaError("ffprobe reported no usable duration") from None
    return Probe(duration, streams.get("video"), streams.get("audio"))


def _analyse(tools: Tools, path: Path, stream: Stream, filters: list[str]) -> list[str]:
    return [
        str(tools.ffmpeg),
        *["-nostdin", "-hide_banner", "-nostats", "-xerror"],
        *_input("mov", path),
        *["-map", f"0:{stream.index}", *filters, "-f", "null", "-"],
    ]


def _metadata(output: bytes) -> list[tuple[float, dict[str, str]]]:
    """Parse what the `metadata` filters print: a header line, then key=value."""
    frames: list[tuple[float, dict[str, str]]] = []
    for line in output.decode("utf-8", errors="replace").splitlines():
        if line.startswith("frame:"):
            frames.append((float(line.rsplit("pts_time:", 1)[1]), {}))
        elif frames:
            key, _, value = line.partition("=")
            frames[-1][1][key] = value
    return frames


def measure_picture(tools: Tools, path: Path, video: Stream) -> Picture:
    # A short d so that every unchanged stretch is reported with its length.
    filters = (
        "format=yuv420p,signalstats,freezedetect=n=-60dB:d=0.05,"
        "metadata=mode=print:file=-"
    )
    output, _ = _run(_analyse(tools, path, video, ["-vf", filters]))
    frames = []
    frozen = []
    freeze_start = None
    for time, values in _metadata(output):
        spread = max(
            int(values[f"lavfi.signalstats.{plane}MAX"])
            - int(values[f"lavfi.signalstats.{plane}MIN"])
            for plane in "YUV"
        )
        frames.append(Frame(time, spread))
        if "lavfi.freezedetect.freeze_end" in values:
            end = float(values["lavfi.freezedetect.freeze_end"])
            if freeze_start is not None:
                frozen.append((freeze_start, end))
            freeze_start = None
        if "lavfi.freezedetect.freeze_start" in values:
            freeze_start = float(values["lavfi.freezedetect.freeze_start"])
    if not frames:
        raise MediaError("ffmpeg decoded no video frames")
    # freezedetect reports no end for a freeze that lasts until the video ends.
    if freeze_start is not None:
        frozen.append((freeze_start, video.end))
    return Picture(frames, frozen)


def measure_sound(tools: Tools, path: Path, audio: Stream) -> Sound:
    filters = "ebur128=peak=true:metadata=1,ametadata=mode=print:file=-"
    output, log = _run(_analyse(tools, path, audio, ["-af", filters]))
    summary = log.rpartition("Summary:")[2]
    loudness = re.search(r"I:\s+(\S+) LUFS", summary)
    peak = re.search(r"Peak:\s+(\S+) dBFS", summary)
    if loudness is None or peak is None:
        raise MediaError("ffmpeg reported no loudness")

    lufs = float(loudness[1])
    dbtp = float(peak[1])
    clips_at = None
    if dbtp > 0:
        blocks = _metadata(output)
        # The metadata peak is linear. It omits a final block under 100 ms,
        # so a peak found only by the summary is in that block.
        clips_at = next(
            (
                time
                for time, values in blocks
                # `true_peak`, or `true_peaks_ch<N>` per channel.
                for key, value in values.items()
                if key.startswith("lavfi.r128.true_peak") and float(value) > 1
            ),
            blocks[-1][0] + 0.1 if blocks else 0.0,
        )
    return Sound(
        # -70 LUFS is the filter's floor: nothing passed its gate.
        loudness=lufs if math.isfinite(lufs) and lufs > -70 else None,
        peak=dbtp if math.isfinite(dbtp) else None,
        clips_at=clips_at,
    )


def extract_frame(tools: Tools, path: Path, video: Stream, time: float) -> bytes:
    """Return the first frame at or after `time` as a JPEG."""
    output, _ = _run(
        [
            str(tools.ffmpeg),
            *["-nostdin", "-v", "error", "-xerror"],
            *["-ss", f"{max(time, 0):.6f}"],
            *_input("mov", path),
            *["-map", f"0:{video.index}", "-frames:v", "1"],
            *["-vf", "scale=out_range=pc,format=yuvj420p"],
            # Through a pipe: ffmpeg would read `%` in an output path as a pattern.
            *["-c:v", "mjpeg", "-q:v", "2", "-f", "image2pipe", "pipe:1"],
        ]
    )
    if not output:
        raise MediaError(f"ffmpeg found no frame at {time:.2f} s")
    return output
