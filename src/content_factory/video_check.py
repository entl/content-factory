"""The automatic checks of a rendered episode."""

import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from content_factory import episode_files, ffmpeg
from content_factory.episode_files import Caption, InputError, Shot, Word
from content_factory.ffmpeg import MediaError, Picture, Probe, Sound, Stream, Tools
from content_factory.report import (
    Check,
    Frame,
    Span,
    Status,
    escape,
    to_json,
    to_text,
)

# Largest max-min of a plane that still counts as one flat colour.
FLAT_SPREAD = 16
MAX_FROZEN_SECONDS = 2.0
SAMPLE_POINTS = (0.1, 0.5, 0.9)
FRAME_NAME = re.compile(r"shot-\d{2,}-[1-3]\.jpg")

EXPECTED = {
    "resolution": "1080x1920",
    "frame_rate": "30 fps, within 0.01",
    "video_codec": "h264",
    "audio_codec": "aac",
    "length": "within 10 % of the voice track's length",
    "speech_end": "video and audio last until speech ends, within 0.05 s",
    "loudness": "-14 LUFS, within 1 LU",
    "clipping": "true peak at most 0.0 dBTP",
    "blank_frames": "no frame of a single flat colour",
    "frozen_picture": "no frozen stretch over 2.0 s (noise tolerance -60 dB)",
    "caption_coverage": "every word covered by a caption cue",
    "burned_in_captions": "captions visible in the picture",
    "sample_frames": "3 frames of every shot",
}
# What can be checked before the episode has its sound.
SILENT_CHECKS = (
    "resolution",
    "frame_rate",
    "video_codec",
    "length",
    "speech_end",
    "blank_frames",
    "frozen_picture",
    "caption_coverage",
    "burned_in_captions",
    "sample_frames",
)


class CheckError(Exception):
    """The checks could not run."""


@dataclass(frozen=True)
class Video:
    path: Path
    probe: Probe


def check_video(episode: Path) -> bool:
    """Check an episode, print and save the reports, return whether it passed."""
    return _report(episode, _Episode)


def check_silent_video(episode: Path) -> bool:
    """`check_video` for a render without sound: the picture's checks only."""
    return _report(episode, _SilentEpisode)


def _report(episode: Path, kind: type["_Episode"]) -> bool:
    if not episode.is_dir():
        raise CheckError(f"not a folder: {escape(str(episode))}")
    output = episode / "out" / "check"
    _remove_old_results(output)
    try:
        tools = ffmpeg.find_tools()
    except ffmpeg.ToolMissingError as error:
        raise CheckError(str(error)) from None

    checks, frames = kind(episode, tools).run()
    passed = all(check.status != "fail" for check in checks)
    text = to_text(checks, passed)
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(
        to_json(checks, frames, passed), encoding="utf-8", newline="\n"
    )
    (output / "report.txt").write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return passed


def _remove_old_results(output: Path) -> None:
    frames = output / "frames"
    # A link here would send removals and writes elsewhere.
    for folder in (output, frames):
        if folder.is_symlink() or folder.is_junction():
            raise CheckError(f"{escape(str(folder))} is a link")
    for name in ("report.txt", "report.json"):
        (output / name).unlink(missing_ok=True)
    if frames.is_dir():
        for path in frames.iterdir():
            if FRAME_NAME.fullmatch(path.name):
                path.unlink()


class _Loaded[T]:
    """An input, or why it cannot be used."""

    def __init__(self, load: Callable[[], T]) -> None:
        self._value: T | None = None
        self.error: str | None = None
        try:
            self._value = load()
        except InputError as error:
            self.error = str(error)

    def get(self) -> T:
        if self._value is None:
            raise InputError(self.error)
        return self._value


class _Episode:
    def __init__(self, folder: Path, tools: Tools) -> None:
        self.folder = folder
        self.tools = tools
        self.frames: list[Frame] = []
        self.video = _Loaded(self._probe_video)
        self.voice = _Loaded(self._voice_length)
        self.words = _Loaded(lambda: episode_files.load_words(folder))
        self.captions = _Loaded(lambda: episode_files.load_captions(folder))
        self.shots = _Loaded(lambda: episode_files.load_shots(folder))
        self.picture = _Loaded(self._measure_picture)
        self.sound = _Loaded(self._measure_sound)

    def run(self) -> tuple[list[Check], list[Frame]]:
        methods: dict[str, Callable[[str], Check]] = {
            "resolution": self._resolution,
            "frame_rate": self._frame_rate,
            "video_codec": self._video_codec,
            "audio_codec": self._audio_codec,
            "length": self._length,
            "speech_end": self._speech_end,
            "loudness": self._loudness,
            "clipping": self._clipping,
            "blank_frames": self._blank_frames,
            "frozen_picture": self._frozen_picture,
            "caption_coverage": self._caption_coverage,
            "burned_in_captions": self._burned_in_captions,
            "sample_frames": self._sample_frames,
        }
        checks = []
        for name, method in methods.items():
            if not self._applies(name):
                continue
            try:
                checks.append(method(name))
            except InputError as error:
                checks.append(
                    Check(name, "fail", None, EXPECTED[name], message=str(error))
                )
        return checks, self.frames

    def _applies(self, name: str) -> bool:
        return True

    def _duration(self) -> float:
        return self.video.get().probe.duration

    # Inputs

    def _probe(self, demuxer: str, name: str) -> Video:
        path = episode_files.find_input(self.folder, name)
        try:
            return Video(path, ffmpeg.probe(self.tools, demuxer, path))
        except MediaError as error:
            raise InputError(f"{name} is unreadable: {error}") from None

    def _probe_video(self) -> Video:
        return self._probe("mov", episode_files.VIDEO)

    def _voice_length(self) -> float:
        probe = self._probe("mp3", episode_files.VOICE).probe
        if probe.audio is None or probe.duration <= 0:
            raise InputError(f"{episode_files.VOICE} is invalid: it has no audio")
        return probe.duration

    def _stream(self, kind: str) -> tuple[Path, Stream]:
        video = self.video.get()
        stream = video.probe.video if kind == "video" else video.probe.audio
        if stream is None:
            raise InputError(f"{episode_files.VIDEO} has no {kind} stream")
        return video.path, stream

    def _measure_picture(self) -> Picture:
        path, stream = self._stream("video")
        try:
            return ffmpeg.measure_picture(self.tools, path, stream)
        except MediaError as error:
            raise InputError(
                f"{episode_files.VIDEO} video is unreadable: {error}"
            ) from None

    def _measure_sound(self) -> Sound:
        path, stream = self._stream("audio")
        try:
            return ffmpeg.measure_sound(self.tools, path, stream)
        except MediaError as error:
            raise InputError(
                f"{episode_files.VIDEO} audio is unreadable: {error}"
            ) from None

    # A stream that cannot be decoded fails the checks that only read headers too.

    def _video_stream(self) -> tuple[Path, Stream]:
        self.picture.get()
        return self._stream("video")

    def _audio_stream(self) -> tuple[Path, Stream]:
        self.sound.get()
        return self._stream("audio")

    # Checks

    def _resolution(self, name: str) -> Check:
        _, video = self._video_stream()
        size = f"{video.width}x{video.height}"
        return _check(name, size == "1080x1920", size)

    def _frame_rate(self, name: str) -> Check:
        _, video = self._video_stream()
        rate = video.frame_rate
        if rate is None:
            return _check(name, False, None, "The video has no average frame rate.")
        return _check(name, abs(rate - 30) <= 0.01, round(rate, 3))

    def _video_codec(self, name: str) -> Check:
        _, video = self._video_stream()
        return _check(name, video.codec == "h264", video.codec)

    def _audio_codec(self, name: str) -> Check:
        _, audio = self._audio_stream()
        return _check(name, audio.codec == "aac", audio.codec)

    def _length(self, name: str) -> Check:
        self._video_stream()
        length = self._duration()
        voice = self.voice.get()
        passed = abs(length - voice) <= 0.1 * voice
        message = f"Video {length:.2f} s, voice track {voice:.2f} s."
        return _check(name, passed, round(length, 3), message)

    def _speech_end(self, name: str) -> Check:
        _, video = self._video_stream()
        _, audio = self._audio_stream()
        speech_end = max(word.end for word in self.words.get())
        stop = min(video.end, audio.end)
        passed = stop >= speech_end - 0.05
        message = (
            f"Video lasts until {video.end:.2f} s, audio until {audio.end:.2f} s, "
            f"speech until {speech_end:.2f} s."
        )
        at = [] if passed else [Span(stop, speech_end)]
        return _check(name, passed, round(stop, 3), message, at)

    def _loudness(self, name: str) -> Check:
        loudness = self.sound.get().loudness
        if loudness is None:
            return _check(name, False, None, "The audio is silent.")
        return _check(name, abs(loudness + 14) <= 1.0 + 1e-9, loudness)

    def _clipping(self, name: str) -> Check:
        sound = self.sound.get()
        if sound.clips_at is None:
            return _check(name, True, sound.peak)
        at = [Span(sound.clips_at, sound.clips_at + 0.1)]
        return _check(name, False, sound.peak, "The audio clips.", at)

    def _blank_frames(self, name: str) -> Check:
        frames = self.picture.get().frames
        _, video = self._stream("video")
        # Each frame is on screen until the next one starts.
        ends = [frame.time for frame in frames[1:]] + [video.end]
        count = 0
        at: list[Span] = []
        previous_blank = False
        for frame, end in zip(frames, ends, strict=True):
            blank = frame.spread <= FLAT_SPREAD
            if blank:
                count += 1
                start = at.pop().start if previous_blank else frame.time
                at.append(Span(start, end))
            previous_blank = blank
        message = f"{count} blank frames." if count else ""
        return _check(name, not count, count, message, at)

    def _frozen_picture(self, name: str) -> Check:
        frozen = self.picture.get().frozen
        longest = max((end - start for start, end in frozen), default=0.0)
        # The margin keeps a stretch of exactly 2 s from failing on rounding.
        at = [
            Span(start, end)
            for start, end in frozen
            if end - start > MAX_FROZEN_SECONDS + 0.001
        ]
        message = "The picture does not change." if at else ""
        return _check(name, not at, round(longest, 3), message, at)

    def _caption_coverage(self, name: str) -> Check:
        missing = uncovered(self.words.get(), self.captions.get())
        message = ""
        if missing:
            listed = ", ".join(f'"{word.word}"' for word in missing)
            message = f"Words without a caption: {listed}"
        at = [Span(word.start, word.end) for word in missing]
        return _check(name, not missing, len(missing), message, at)

    def _burned_in_captions(self, name: str) -> Check:
        message = "The picture was not checked for captions; a person must look at it."
        return Check(name, "not_verified", None, EXPECTED[name], message=message)

    def _sample_frames(self, name: str) -> Check:
        shots: list[Shot] = self.shots.get()
        times = [frame.time for frame in self.picture.get().frames]
        path, video = self._stream("video")
        folder = self.folder / "out" / "check" / "frames"
        folder.mkdir(parents=True, exist_ok=True)

        problems = []
        for number, shot in enumerate(shots, start=1):
            for sample, point in enumerate(SAMPLE_POINTS, start=1):
                time = shot.start + point * (shot.end - shot.start)
                if time >= video.end:
                    problems.append(
                        f'Shot "{shot.id}" is sampled at {time:.2f} s, '
                        "past the end of the video."
                    )
                    break
                # The frame on screen at `time` is the last to start by then.
                shown = max((t for t in times if t <= time + 1e-6), default=times[0])
                try:
                    jpeg = ffmpeg.extract_frame(self.tools, path, video, shown - 0.001)
                except MediaError as error:
                    problems.append(f'Shot "{shot.id}": {error}.')
                    break
                file_name = f"shot-{number:02d}-{sample}.jpg"
                (folder / file_name).write_bytes(jpeg)
                self.frames.append(
                    Frame(shot.id, time, f"out/check/frames/{file_name}")
                )
        return _check(name, not problems, len(self.frames), " ".join(problems))


class _SilentEpisode(_Episode):
    """An episode whose video has no sound yet; an audio stream is ignored."""

    def run(self) -> tuple[list[Check], list[Frame]]:
        checks, frames = super().run()
        expected = "video lasts until speech ends, within 0.05 s"
        return [
            replace(check, expected=expected) if check.id == "speech_end" else check
            for check in checks
        ], frames

    def _applies(self, name: str) -> bool:
        return name in SILENT_CHECKS

    def _duration(self) -> float:
        # The container's duration would include an audio stream.
        return self._stream("video")[1].end

    def _speech_end(self, name: str) -> Check:
        _, video = self._video_stream()
        speech_end = max(word.end for word in self.words.get())
        passed = video.end >= speech_end - 0.05
        message = (
            f"Video lasts until {video.end:.2f} s, speech until {speech_end:.2f} s."
        )
        at = [] if passed else [Span(video.end, speech_end)]
        return _check(name, passed, round(video.end, 3), message, at)


def _check(
    name: str,
    passed: bool,
    measured: float | str | None,
    message: str = "",
    at: list[Span] | None = None,
) -> Check:
    status: Status = "pass" if passed else "fail"
    return Check(name, status, measured, EXPECTED[name], at or [], message)


def _tokens(text: str) -> list[str]:
    """Split text into words without case or punctuation."""
    tokens = []
    for part in re.split(r"[\s\u2013\u2014\u2026]+|\.{2,}", text):
        folded = unicodedata.normalize("NFC", part.casefold())
        # Letters, numbers and the marks that belong to letters.
        token = "".join(c for c in folded if unicodedata.category(c)[0] in "LNM")
        if any(unicodedata.category(c)[0] in "LN" for c in token):
            tokens.append(token)
    return tokens


def uncovered(words: list[Word], captions: list[Caption]) -> list[Word]:
    """Return the words that no overlapping cue has an unused occurrence of."""
    # Using the earliest-ending cue first leaves the later ones for later words.
    cues = [
        (cue, Counter(_tokens(cue.text)))
        for cue in sorted(captions, key=lambda cue: cue.end)
    ]
    missing = []
    for word in sorted(words, key=lambda word: (word.start, word.end)):
        covered = True
        for token in _tokens(word.word):
            for cue, unused in cues:
                overlaps = cue.start <= word.end and word.start <= cue.end
                if overlaps and unused[token] > 0:
                    unused[token] -= 1
                    break
            else:
                covered = False
        if not covered:
            missing.append(word)
    return missing
