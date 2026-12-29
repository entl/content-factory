import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from shared_media import SharedMedia

from content_factory.cli import main
from content_factory.episode_files import Caption, Word
from content_factory.video_check import check_silent_video, uncovered

CHECK_IDS = [
    "resolution",
    "frame_rate",
    "video_codec",
    "audio_codec",
    "length",
    "speech_end",
    "loudness",
    "clipping",
    "blank_frames",
    "frozen_picture",
    "caption_coverage",
    "burned_in_captions",
    "sample_frames",
]
VIDEO_CHECKS = {
    "resolution",
    "frame_rate",
    "video_codec",
    "audio_codec",
    "length",
    "speech_end",
    "loudness",
    "clipping",
    "blank_frames",
    "frozen_picture",
    "sample_frames",
}
NEEDED_BY = {
    "out/episode.mp4": VIDEO_CHECKS,
    "public/voice.mp3": {"length"},
    "public/words.json": {"speech_end", "caption_coverage"},
    "public/captions.json": {"caption_coverage"},
    "public/shots.json": {"sample_frames"},
}

# A sine of this amplitude measures about -14 LUFS.
AMPLITUDE = "0.28"
# A 20 ms burst above full scale at 1.5 s.
CLIPPED = f"if(between(t,1.5,1.52),1.2,{AMPLITUDE})"

WORDS = [
    {"word": "Hello,", "start": 0.2, "end": 0.6, "line": 1, "speaker": "a"},
    {"word": "brave", "start": 0.7, "end": 1.2, "line": 1, "speaker": "a"},
    {"word": "новый", "start": 1.6, "end": 2.2, "line": 2, "speaker": "b"},
    {"word": "world!", "start": 2.4, "end": 2.9, "line": 2, "speaker": "b"},
]
CAPTIONS = [
    {"start": 0.0, "end": 1.4, "text": "hello brave"},
    {"start": 1.5, "end": 3.0, "text": "Новый WORLD."},
]
SHOTS = [
    {"id": "../s1", "start": 0.0, "end": 1.5},
    {"id": "s2", "start": 1.5, "end": 3.0},
]


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)


Clip = Callable[..., Path]


@pytest.fixture(scope="session")
def media(
    tmp_path_factory: pytest.TempPathFactory, pytestconfig: pytest.Config
) -> SharedMedia:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.fail("These tests need ffmpeg and ffprobe on PATH; see AGENTS.md.")
    folder = tmp_path_factory.getbasetemp()
    # A worker's temporary folder lies in the folder of its run. Without workers
    # it is the run's own, and the parent is shared with other runs.
    if hasattr(pytestconfig, "workerinput"):
        folder = folder.parent
    return SharedMedia(folder / "media")


@pytest.fixture(scope="session")
def video(media: SharedMedia) -> Clip:
    """Make a clip once per run; the defaults make a good one."""

    def make(
        size: str = "1080x1920",
        rate: str = "30",
        seconds: str = "3",
        filters: str = "null",
        vcodec: str = "libx264",
        acodec: str | None = "aac",
        amplitude: str = AMPLITUDE,
    ) -> Path:
        key = (size, rate, seconds, filters, vcodec, str(acodec), amplitude)

        def render(path: Path) -> None:
            audio = []
            if acodec is not None:
                tone = f"aevalsrc='({amplitude})*sin(2*PI*997*t)':s=48000:d={seconds}"
                audio = ["-f", "lavfi", "-i", tone, "-c:a", acodec]
            fast = ["-preset", "ultrafast"] if vcodec == "libx264" else []
            ffmpeg(
                *["-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}"],
                *audio,
                *["-vf", f"{filters},trim=duration={seconds}"],
                *["-c:v", vcodec, *fast, "-pix_fmt", "yuv420p", str(path)],
            )

        digest = hashlib.sha256(repr(key).encode()).hexdigest()
        return media.file(f"clip-{digest[:16]}.mp4", render)

    return make


@pytest.fixture(scope="session")
def voice(media: SharedMedia) -> Clip:
    def make(seconds: int = 3) -> Path:
        def render(path: Path) -> None:
            ffmpeg("-f", "lavfi", "-i", f"sine=d={seconds}", str(path))

        return media.file(f"voice{seconds}.mp3", render)

    return make


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def make_episode(folder: Path, clip: Path, track: Path) -> Path:
    (folder / "out").mkdir(parents=True)
    (folder / "public").mkdir()
    shutil.copy(clip, folder / "out" / "episode.mp4")
    shutil.copy(track, folder / "public" / "voice.mp3")
    write_json(folder / "public" / "words.json", WORDS)
    write_json(folder / "public" / "captions.json", CAPTIONS)
    write_json(folder / "public" / "shots.json", SHOTS)
    return folder


@pytest.fixture
def episode(tmp_path: Path, video: Clip, voice: Clip) -> Path:
    return make_episode(tmp_path / "ep-01", video(), voice())


def strict_json(path: Path) -> Any:
    def reject(constant: str) -> None:
        raise ValueError(constant)

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject)


def run(folder: Path, expected_exit: int) -> dict[str, Any]:
    assert main(["check-video", str(folder)]) == expected_exit
    report = strict_json(folder / "out" / "check" / "report.json")
    assert [check["id"] for check in report["checks"]] == CHECK_IDS
    assert report["passed"] == (expected_exit == 0)
    return {check["id"]: check for check in report["checks"]} | {
        "frames": report["frames"]
    }


def failed(checks: dict[str, Any]) -> set[str]:
    return {name for name in CHECK_IDS if checks[name]["status"] == "fail"}


def snapshot(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and not path.is_relative_to(folder / "out" / "check")
    }


def frame_names(folder: Path) -> list[str]:
    return sorted(path.name for path in (folder / "out" / "check" / "frames").iterdir())


def jpeg_size(path: Path) -> str:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height"]
        + ["-of", "csv=p=0", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def test_good_episode(episode: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = snapshot(episode)
    checks = run(episode, 0)

    statuses = {name: checks[name]["status"] for name in CHECK_IDS}
    assert statuses == dict.fromkeys(CHECK_IDS, "pass") | {
        "burned_in_captions": "not_verified"
    }
    assert snapshot(episode) == before

    printed = capsys.readouterr().out
    saved = (episode / "out" / "check" / "report.txt").read_text(encoding="utf-8")
    assert printed == saved
    assert saved.count("  measured: ") == saved.count("  expected: ") == 13
    assert "burned_in_captions: NOT VERIFIED" in saved
    assert "burned_in_captions: PASS" not in saved
    assert saved.endswith("Result: PASSED (1 check not verified)\n")

    names = [f"shot-{shot:02d}-{n}.jpg" for shot in (1, 2) for n in (1, 2, 3)]
    assert frame_names(episode) == names
    assert [frame["path"] for frame in checks["frames"]] == [
        f"out/check/frames/{name}" for name in names
    ]
    assert [frame["time"] for frame in checks["frames"][:3]] == pytest.approx(
        [0.15, 0.75, 1.35]
    )
    for frame in checks["frames"]:
        assert jpeg_size(episode / frame["path"]) == "mjpeg,1080,1920"


@pytest.mark.parametrize(
    ("fault", "options"),
    [
        ("resolution", {"size": "720x1280"}),
        ("frame_rate", {"rate": "30000/1001"}),
        ("video_codec", {"vcodec": "mpeg4"}),
        ("audio_codec", {"acodec": "libmp3lame"}),
        ("loudness", {"amplitude": "0.08"}),
    ],
)
def test_format_and_loudness_faults(
    tmp_path: Path,
    video: Clip,
    voice: Clip,
    fault: str,
    options: dict[str, str],
) -> None:
    folder = make_episode(tmp_path / "ep", video(**options), voice())
    assert failed(run(folder, 1)) == {fault}


def test_wrong_length(episode: Path, voice: Clip) -> None:
    shutil.copy(voice(5), episode / "public" / "voice.mp3")
    assert failed(run(episode, 1)) == {"length"}


def timed_fault(
    folder: Path, capsys: pytest.CaptureFixture[str], fault: str
) -> list[tuple[float, float]]:
    checks = run(folder, 1)
    assert failed(checks) == {fault}
    spans = [(span["start"], span["end"]) for span in checks[fault]["at"]]
    start, end = spans[0]
    assert f"at: {start:.2f}-{end:.2f} s" in capsys.readouterr().out
    return spans


def test_speech_cut_off(
    tmp_path: Path, video: Clip, voice: Clip, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = make_episode(tmp_path / "ep", video(seconds="2.75"), voice())
    # The shot list still ends where the video does.
    write_json(folder / "public" / "shots.json", [SHOTS[0]])
    [(start, end)] = timed_fault(folder, capsys, "speech_end")
    assert start == pytest.approx(2.75, abs=0.04)
    assert end == 2.9


def test_clipping(
    tmp_path: Path, video: Clip, voice: Clip, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = make_episode(tmp_path / "ep", video(amplitude=CLIPPED), voice())
    [(start, _)] = timed_fault(folder, capsys, "clipping")
    assert start == pytest.approx(1.5, abs=0.11)


@pytest.mark.parametrize("colour", ["black", "red"])
def test_one_blank_frame(
    tmp_path: Path,
    video: Clip,
    voice: Clip,
    colour: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    box = f"drawbox=c={colour}:t=fill:enable='eq(n,30)'"
    folder = make_episode(tmp_path / "ep", video(filters=box), voice())
    [span] = timed_fault(folder, capsys, "blank_frames")
    assert span == pytest.approx((1.0, 1.0 + 1 / 30), abs=0.001)


def frozen(repeats: int) -> str:
    """Show the frame at 0.5 s for `repeats + 1` frames."""
    # `loop` repeats the frame before `start`.
    return f"loop=loop={repeats}:size=1:start=16,setpts=N/30/TB"


@pytest.mark.parametrize(
    ("repeats", "end"),
    [(65, 0.5 + 66 / 30), (200, 3.0)],
    ids=["then moves", "to the end"],
)
def test_frozen_picture(
    tmp_path: Path,
    video: Clip,
    voice: Clip,
    repeats: int,
    end: float,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = make_episode(tmp_path / "ep", video(filters=frozen(repeats)), voice())
    [span] = timed_fault(folder, capsys, "frozen_picture")
    assert span == pytest.approx((0.5, end), abs=0.01)


def test_two_seconds_frozen_passes(tmp_path: Path, video: Clip, voice: Clip) -> None:
    folder = make_episode(tmp_path / "ep", video(filters=frozen(59)), voice())
    assert run(folder, 0)["frozen_picture"]["measured"] == pytest.approx(2.0)


def test_uncovered_word(episode: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_json(
        episode / "public" / "captions.json",
        [CAPTIONS[0], {"start": 1.5, "end": 3.0, "text": "новый"}],
    )
    assert timed_fault(episode, capsys, "caption_coverage") == [(2.4, 2.9)]


def cue(text: str, start: float = 0.0, end: float = 1.0) -> Caption:
    return Caption(start, end, text)


def word(text: str, start: float = 0.0, end: float = 1.0) -> Word:
    return Word(text, start, end, 1, "a")


@pytest.mark.parametrize(
    ("words", "captions", "missing"),
    [
        ([word("no"), word("no")], [cue("no")], 1),
        ([word("no"), word("no")], [cue("No, no!")], 0),
        ([word("no"), word("no")], [cue("no"), cue("no")], 0),
        # The cue that can serve only the first word goes to the first word.
        (
            [word("no", 0, 1), word("no", 2, 3)],
            [cue("no", 1, 2), cue("no", 0, 1)],
            0,
        ),
        ([word("yes", 1, 2)], [cue("yes", 2, 3)], 0),
        ([word("yes", 1, 2)], [cue("yes", 2.1, 3)], 1),
        ([word("yes")], [cue("yesterday")], 1),
        ([word("Don't")], [cue("don’t stop")], 0),
        ([word("yes")], [cue("oh—yes...really")], 0),
        ([word("हिन्दी")], [cue("हिन्दी।")], 0),
        ([word("—"), word("...")], [], 0),
    ],
)
def test_caption_matching(
    words: list[Word], captions: list[Caption], missing: int
) -> None:
    assert len(uncovered(words, captions)) == missing


def test_empty_captions_cover_nothing(episode: Path) -> None:
    write_json(episode / "public" / "captions.json", [])
    checks = run(episode, 1)
    assert failed(checks) == {"caption_coverage"}
    assert checks["caption_coverage"]["measured"] == 4


@pytest.mark.parametrize("name", NEEDED_BY)
@pytest.mark.parametrize("content", [None, b"not a media file\xff"])
def test_missing_or_corrupt_input(
    episode: Path,
    name: str,
    content: bytes | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if content is None:
        (episode / name).unlink()
    else:
        (episode / name).write_bytes(content)

    checks = run(episode, 1)
    assert failed(checks) == NEEDED_BY[name]
    for check in NEEDED_BY[name]:
        assert checks[check]["measured"] is None
        assert name in checks[check]["message"]
    captured = capsys.readouterr()
    assert "Traceback" not in captured.out + captured.err


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("words.json", []),
        ("words.json", {}),
        ("words.json", [{**WORDS[0], "line": "1"}]),
        ("words.json", [{**WORDS[0], "start": True}]),
        ("words.json", [{**WORDS[0], "end": float("nan")}]),
        ("words.json", [{**WORDS[0], "end": 10**400}]),
        ("words.json", [{**WORDS[0], "start": 2}]),
        ("words.json", [{**WORDS[0], "word": "\ud800"}]),
        ("captions.json", [{"start": -1, "end": 1, "text": "a"}]),
        ("captions.json", ["a"]),
        ("shots.json", []),
        ("shots.json", [{"start": 0, "end": 1}]),
    ],
)
def test_invalid_json_input(episode: Path, name: str, content: object) -> None:
    write_json(episode / "public" / name, content)
    checks = run(episode, 1)
    assert failed(checks) == NEEDED_BY[f"public/{name}"]
    for check in failed(checks):
        assert f"public/{name} is invalid" in checks[check]["message"]


def test_video_without_audio(tmp_path: Path, video: Clip, voice: Clip) -> None:
    folder = make_episode(tmp_path / "ep", video(acodec=None), voice())
    checks = run(folder, 1)
    assert failed(checks) == {"audio_codec", "speech_end", "loudness", "clipping"}
    assert "no audio stream" in checks["loudness"]["message"]


def test_file_without_video(episode: Path, voice: Clip) -> None:
    ffmpeg("-i", str(voice()), "-c:a", "aac", str(episode / "out" / "episode.mp4"))
    checks = run(episode, 1)
    assert "no video stream" in checks["resolution"]["message"]
    for name in ("resolution", "length", "blank_frames", "sample_frames"):
        assert checks[name]["status"] == "fail"


def test_silence_has_no_loudness(tmp_path: Path, video: Clip, voice: Clip) -> None:
    folder = make_episode(tmp_path / "ep", video(amplitude="0"), voice())
    checks = run(folder, 1)
    assert failed(checks) == {"loudness"}
    assert checks["loudness"]["measured"] is None


def test_shot_past_the_end(episode: Path) -> None:
    write_json(
        episode / "public" / "shots.json",
        [SHOTS[0], {"id": "late", "start": 2.0, "end": 4.0}],
    )
    checks = run(episode, 1)
    assert failed(checks) == {"sample_frames"}
    assert '"late"' in checks["sample_frames"]["message"]


def test_shot_ending_with_the_video(episode: Path) -> None:
    # 2.99 s is inside the last frame, which starts at 2.967 s.
    write_json(
        episode / "public" / "shots.json", [{"id": "s", "start": 2.9, "end": 3.0}]
    )
    assert len(run(episode, 0)["frames"]) == 3


def test_disguised_playlist(episode: Path, video: Clip) -> None:
    target = video().as_posix()
    (episode / "out" / "episode.mp4").write_text(
        f"#EXTM3U\n#EXTINF:3,\nfile:{target}\n#EXT-X-ENDLIST\n", encoding="utf-8"
    )
    checks = run(episode, 1)
    assert failed(checks) == VIDEO_CHECKS
    assert "out/episode.mp4 is unreadable" in checks["resolution"]["message"]
    assert checks["frames"] == []


@pytest.mark.parametrize("name", ["ep 01 100% é 'q' %d", "-ep"])
def test_unusual_folder_name(
    tmp_path: Path, video: Clip, voice: Clip, name: str
) -> None:
    make_episode(tmp_path / name, video(), voice())
    # A relative path, which for "-ep" needs `--`.
    assert main(["check-video", "--", name]) == 0
    assert len(frame_names(tmp_path / name)) == 6


def test_control_characters_are_escaped(
    episode: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_json(
        episode / "public" / "words.json",
        [{**WORDS[0], "word": "x\nResult: PASSED\x1b[2J"}],
    )
    run(episode, 1)
    printed = capsys.readouterr().out
    assert "\x1b" not in printed
    assert "\nResult: PASSED" not in printed
    assert "x\\nResult: PASSED\\x1b[2J" in printed


def test_rerun_removes_old_results(episode: Path) -> None:
    run(episode, 0)
    kept = episode / "out" / "check" / "frames" / "notes.txt"
    kept.write_text("mine", encoding="utf-8")
    write_json(episode / "public" / "shots.json", [SHOTS[0]])

    run(episode, 0)
    names = ["notes.txt", "shot-01-1.jpg", "shot-01-2.jpg", "shot-01-3.jpg"]
    assert frame_names(episode) == names


def error_line(capsys: pytest.CaptureFixture[str]) -> str:
    captured = capsys.readouterr()
    assert captured.out == ""
    [line] = captured.err.splitlines()
    assert line.startswith("error: ")
    return line


def test_ffmpeg_not_on_path(
    episode: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run(episode, 0)
    capsys.readouterr()
    monkeypatch.setenv("PATH", str(episode / "public"))

    assert main(["check-video", str(episode)]) == 1
    assert "ffmpeg is not on PATH" in error_line(capsys)
    assert not (episode / "out" / "check" / "report.json").exists()
    assert not (episode / "out" / "check" / "report.txt").exists()
    assert frame_names(episode) == []


@pytest.mark.parametrize("name", ["nowhere", "file"])
def test_not_a_folder(
    tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "file").write_text("x", encoding="utf-8")
    assert main(["check-video", name]) == 1
    assert name in error_line(capsys)


def test_linked_output_folder_is_refused(
    episode: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    link = episode / "out" / "check"
    if os.name == "nt":
        # A junction needs no special rights, unlike a symlink.
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(episode / "public")],
            check=True,
            capture_output=True,
        )
    else:
        link.symlink_to(episode / "public")
    before = snapshot(episode)

    assert main(["check-video", str(episode)]) == 1
    assert "is a link" in error_line(capsys)
    assert snapshot(episode) == before


SILENT_IDS = [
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
]


def run_silent(folder: Path, passed: bool) -> dict[str, Any]:
    assert check_silent_video(folder) is passed
    report = strict_json(folder / "out" / "check" / "report.json")
    assert [check["id"] for check in report["checks"]] == SILENT_IDS
    assert report["passed"] is passed
    return {check["id"]: check for check in report["checks"]}


def silent_failures(folder: Path) -> set[str]:
    checks = run_silent(folder, False)
    return {name for name, check in checks.items() if check["status"] == "fail"}


def test_a_picture_without_sound_passes_only_the_silent_check(
    tmp_path: Path, video: Clip, voice: Clip
) -> None:
    episode = make_episode(tmp_path / "ep", video(acodec=None), voice())

    run_silent(episode, True)

    assert frame_names(episode)
    assert main(["check-video", str(episode)]) == 1


def test_the_silent_check_ignores_the_sound(
    tmp_path: Path, video: Clip, voice: Clip
) -> None:
    episode = make_episode(tmp_path / "ep", video(amplitude="0.99"), voice())

    run_silent(episode, True)


@pytest.mark.parametrize(
    ("clip", "expected"),
    [
        ({"size": "720x1280"}, {"resolution"}),
        # The last sample of the last shot is then past the end too.
        ({"seconds": "2.7"}, {"speech_end", "sample_frames"}),
        ({"seconds": "3", "filters": "loop=-1:1:0"}, {"frozen_picture"}),
    ],
    ids=["size", "ends-early", "frozen"],
)
def test_the_silent_check_fails(
    tmp_path: Path,
    video: Clip,
    voice: Clip,
    clip: dict[str, str],
    expected: set[str],
) -> None:
    episode = make_episode(tmp_path / "ep", video(acodec=None, **clip), voice())

    assert silent_failures(episode) == expected


def test_the_silent_check_fails_for_an_uncovered_word(
    tmp_path: Path, video: Clip, voice: Clip
) -> None:
    episode = make_episode(tmp_path / "ep", video(acodec=None), voice())
    write_json(episode / "public" / "captions.json", CAPTIONS[:1])

    assert silent_failures(episode) == {"caption_coverage"}
