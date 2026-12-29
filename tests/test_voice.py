"""`content-factory voice`, with a fake ElevenLabs connection."""

import base64
import hashlib
import json
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.client import HTTPSConnection, IncompleteRead
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from content_factory import elevenlabs, episode_files
from content_factory.cli import main

SAMPLE = Path(__file__).parent / "fixtures" / "lines.json"
API_KEY = "sk_DISTINCTIVE-fake-key-93817"
SECONDS_PER_FRAME = 1152 / 44100


def frame(fill: int = 0, *, mono: bool = False, rate_index: int = 0) -> bytes:
    """One synthetic 128 kbit/s MPEG-1 layer III frame."""
    header = bytes([0xFF, 0xFB, 0x90 | rate_index << 2, 0xC0 if mono else 0x00])
    rate = (44100, 48000, 32000)[rate_index]
    return header + bytes([fill]) * (144 * 128000 // rate - 4)


def info_frame(tag: bytes = b"Info") -> bytes:
    plain = frame()
    return plain[:36] + tag + plain[40:]


ID3V2 = b"ID3\x04\x00\x00\x00\x00\x00\x05" + b"tags!"
ID3V1 = b"TAG" + b" " * 125


def alignment(text: str) -> dict[str, Any]:
    """Character number i is spoken from i/100 to (i + 1)/100 seconds."""
    return {
        "characters": list(text),
        "character_start_times_seconds": [i / 100 for i in range(len(text))],
        "character_end_times_seconds": [(i + 1) / 100 for i in range(len(text))],
    }


@dataclass
class Sent:
    voice_id: str
    text: str
    model: str
    headers: dict[str, str]
    path: str


@dataclass
class Answer:
    status: int = 200
    cost: str | None = None
    body: bytes | None = None  # None: a good response for the text
    audio: bytes | None = None
    connect_error: Exception | None = None
    send_error: Exception | None = None
    read_error: Exception | None = None


def response_body(text: str, audio: bytes | None = None, **changes: object) -> bytes:
    audio = frame() * 40 if audio is None else audio
    body = {
        "audio_base64": base64.b64encode(audio).decode(),
        "alignment": alignment(text),
    }
    return json.dumps(body | changes).encode()


@dataclass
class Fake:
    """Stands in for HTTPSConnection. Answers are used in order, then defaults."""

    answers: list[Answer] = field(default_factory=list)
    sent: list[Sent] = field(default_factory=list)
    connections: int = 0
    on_request: Callable[[], None] = lambda: None

    def __call__(self, host: str, **kwargs: Any) -> "Connection":
        assert host == "api.elevenlabs.io"
        assert kwargs["timeout"] > 0
        assert kwargs["context"].check_hostname
        return Connection(self)

    @property
    def texts(self) -> list[str]:
        return [request.text for request in self.sent]


class Connection:
    def __init__(self, fake: Fake) -> None:
        self.fake = fake
        self.answer = Answer()
        self.connected = False

    def connect(self) -> None:
        self.fake.connections += 1
        self.answer = self.fake.answers.pop(0) if self.fake.answers else Answer()
        if self.answer.connect_error:
            raise self.answer.connect_error
        self.connected = True

    def request(
        self, method: str, path: str, body: bytes, headers: dict[str, str]
    ) -> None:
        assert self.connected, "connect() must come first"
        assert method == "POST"
        _, _, _, voice_id, rest = path.split("/")
        assert rest == "with-timestamps?output_format=mp3_44100_128"
        data = json.loads(body)
        self.fake.on_request()
        self.fake.sent.append(
            Sent(voice_id, data["text"], data["model_id"], headers, path)
        )
        if self.answer.send_error:
            raise self.answer.send_error

    def getresponse(self) -> "Response":
        return Response(self.answer, self.fake.sent[-1].text)

    def close(self) -> None:
        pass


class Response:
    def __init__(self, answer: Answer, text: str) -> None:
        self.answer = answer
        self.text = text
        self.status = answer.status

    def getheader(self, name: str) -> str | None:
        assert name == "character-cost"
        return self.answer.cost

    def read(self) -> bytes:
        if self.answer.read_error:
            raise self.answer.read_error
        if self.answer.body is not None:
            return self.answer.body
        return response_body(self.text, self.answer.audio)


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(path))
    monkeypatch.setenv("ELEVENLABS_API_KEY", API_KEY)
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "100000")
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", "100000")
    assert main(["init"]) == 0
    write_lines(path, json.loads(SAMPLE.read_text(encoding="utf-8")))
    return path


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Fake:
    stand_in = Fake()
    monkeypatch.setattr(elevenlabs, "HTTPSConnection", stand_in)
    return stand_in


def episode(data_dir: Path, name: str = "ep-01") -> Path:
    return data_dir / "serials" / "the-door" / "episodes" / name


def write_lines(data_dir: Path, document: object, name: str = "ep-01") -> None:
    episode(data_dir, name).mkdir(parents=True, exist_ok=True)
    text = json.dumps(document, ensure_ascii=False)
    (episode(data_dir, name) / "lines.json").write_text(text, encoding="utf-8")


def vo(text: str, speaker: str = "Narrator") -> dict[str, str]:
    return {"type": "VO", "speaker": speaker, "text": text}


def take(*rows: dict[str, str]) -> dict[str, Any]:
    voices = {"Narrator": "fakeVoiceNarrator", "Mira": "fakeVoiceMira"}
    return {"voices": voices, "rows": list(rows)}


THREE = take(vo("aaaa"), vo("bbbbbb"), vo("cccccccc"))  # 4, 6 and 8 credits


def run(*extra: str, name: str = "ep-01") -> int:
    return main(["voice", "the-door", name, *extra])


def output(data_dir: Path, name: str) -> Any:
    return json.loads((episode(data_dir) / "public" / name).read_bytes())


def outputs(data_dir: Path) -> dict[str, bytes]:
    public = episode(data_dir) / "public"
    return {path.name: path.read_bytes() for path in sorted(public.glob("*"))}


def ledger(data_dir: Path) -> list[dict[str, Any]]:
    path = data_dir / "voice" / "usage.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def outcomes(data_dir: Path) -> list[tuple[str, int]]:
    return [(e["outcome"], e["credits"]) for e in ledger(data_dir) if "outcome" in e]


def saved(data_dir: Path) -> list[Path]:
    return sorted((data_dir / "voice").glob("*.json"))


def error_line(capsys: pytest.CaptureFixture[str]) -> str:
    error = capsys.readouterr().err
    assert error.startswith("error: ")
    assert error.count("\n") == 1
    assert "Traceback" not in error
    return error


def refused(
    fake: Fake, capsys: pytest.CaptureFixture[str], *extra: str, name: str = "ep-01"
) -> str:
    """A run that fails without trying to connect."""
    before = fake.connections
    capsys.readouterr()
    assert run(*extra, name=name) == 1
    assert fake.connections == before
    return error_line(capsys)


def test_sample_produces_the_three_files(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run() == 0

    assert sorted(outputs(data_dir)) == ["lines_timed.json", "voice.mp3", "words.json"]
    second = 40 * SECONDS_PER_FRAME
    narrator = {"line": 1, "speaker": "Narrator"}
    mira = {"line": 3, "speaker": "Mira"}
    assert output(data_dir, "words.json") == [
        {"word": "The", "start": 0.0, "end": 0.03, **narrator},
        {"word": "door", "start": 0.04, "end": 0.08, **narrator},
        {"word": "was", "start": 0.09, "end": 0.12, **narrator},
        {"word": "open.", "start": 0.13, "end": 0.18, **narrator},
        {
            "word": "Hello?",
            "start": round(second, 3),
            "end": round(second + 0.06, 3),
            **mira,
        },
    ]
    assert output(data_dir, "lines_timed.json") == [
        {"line": 0, "type": "MUSIC", "text": "slow piano", "cue": 0},
        {
            "line": 1,
            "type": "VO",
            "speaker": "Narrator",
            "text": "The door was open.",
            "start": 0.0,
            "end": 0.18,
        },
        {"line": 2, "type": "SFX", "text": "door creaks", "cue": 0.18},
        {
            "line": 3,
            "type": "LINE",
            "speaker": "Mira",
            "text": "Hello?",
            "start": round(second, 3),
            "end": round(second + 0.06, 3),
        },
    ]
    out = capsys.readouterr().out
    assert str(episode(data_dir) / "public") in out
    assert "Credits used: 24" in out
    assert "Rows reused: 0" in out


def test_a_reader_of_an_output_file_does_not_fail_the_run(
    data_dir: Path, fake: Fake
) -> None:
    """A backup reads these files while the factory works."""
    write_lines(data_dir, take(vo("aaaa")))
    words = episode(data_dir) / "public" / "words.json"
    words.parent.mkdir()
    words.write_bytes(b"old")

    def read_while_the_files_are_written() -> None:
        reader = words.open("rb")
        threading.Timer(0.3, reader.close).start()

    fake.on_request = read_while_the_files_are_written

    assert run() == 0
    assert words.read_bytes() != b"old"


def test_words_are_what_check_video_reads(data_dir: Path, fake: Fake) -> None:
    write_lines(data_dir, take(vo("[sighs] Wait \u2014 what?"), vo("Now.", "Mira")))
    assert run() == 0

    words = episode_files.load_words(episode(data_dir))
    assert [(word.word, word.line, word.speaker) for word in words] == [
        ("Wait", 0, "Narrator"),
        ("\u2014", 0, "Narrator"),
        ("what?", 0, "Narrator"),
        ("Now.", 1, "Mira"),
    ]
    assert episode_files.find_input(episode(data_dir), episode_files.VOICE)


def test_non_ascii_text_stays_readable(data_dir: Path, fake: Fake) -> None:
    write_lines(data_dir, take(vo("Où ça?  Là!"), {"type": "SFX", "text": "écho"}))
    assert run() == 0
    words = (episode(data_dir) / "public" / "words.json").read_text(encoding="utf-8")
    assert "Où" in words and "ça?" in words and "Là!" in words
    assert "écho" in (episode(data_dir) / "public" / "lines_timed.json").read_text(
        encoding="utf-8"
    )


def test_audio_tags_are_sent_but_are_not_words(data_dir: Path, fake: Fake) -> None:
    text = "[low, quiet voice] Run[gasps]now. [laughs]"
    write_lines(data_dir, take(vo(text), {"type": "SFX", "text": "[bang]"}))
    assert run() == 0

    assert fake.texts == [text]
    assert ledger(data_dir)[0]["estimate"] == len(text)

    def at(word: str) -> tuple[float, float]:
        start = text.index(word)
        return start / 100, (start + len(word)) / 100

    words = output(data_dir, "words.json")
    assert [(w["word"], (w["start"], w["end"])) for w in words] == [
        ("Run", at("Run")),
        ("now.", at("now.")),
    ]
    spoken, cue = output(data_dir, "lines_timed.json")
    assert spoken["text"] == text
    assert (spoken["start"], spoken["end"]) == (at("Run")[0], at("now.")[1])
    assert cue["cue"] == spoken["end"]


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("a [ b", ["a", "[", "b"]),
        ("a ] b", ["a", "]", "b"]),
        ("[x]a[y][z]b", ["a", "b"]),
    ],
)
def test_only_closed_brackets_are_tags(
    data_dir: Path, fake: Fake, text: str, words: list[str]
) -> None:
    write_lines(data_dir, take(vo(text)))
    assert run() == 0
    assert [word["word"] for word in output(data_dir, "words.json")] == words


def test_alignment_without_the_tags(data_dir: Path, fake: Fake) -> None:
    write_lines(data_dir, take(vo("[whispers] Hi")))
    fake.answers = [Answer(body=response_body("Hi"))]
    assert run() == 0
    assert [word["word"] for word in output(data_dir, "words.json")] == ["Hi"]


def test_one_request_per_distinct_spoken_row(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    document = take(
        {"type": "MUSIC", "text": "slow piano"},
        vo("One."),
        {"type": "SFX", "text": "bang"},
        {"type": "LINE", "speaker": "Mira", "text": "Two."},
        vo("One."),
        vo("One.", "Mira"),
    )
    write_lines(data_dir, document)
    assert run() == 0

    assert [(s.voice_id, s.model, s.text) for s in fake.sent] == [
        ("fakeVoiceNarrator", "eleven_v4", "One."),
        ("fakeVoiceMira", "eleven_v4", "Two."),
        ("fakeVoiceMira", "eleven_v4", "One."),
    ]
    assert all(s.headers["xi-api-key"] == API_KEY for s in fake.sent)
    assert "Rows reused: 1" in capsys.readouterr().out


def test_offsets_come_from_frames_and_extra_data_is_dropped(
    data_dir: Path, fake: Fake
) -> None:
    write_lines(data_dir, take(vo("aaaa"), vo("bbbb"), vo("cccc")))
    fake.answers = [
        Answer(audio=ID3V2 + info_frame() + frame(1) * 100 + ID3V1),
        Answer(audio=info_frame(b"Xing") + frame(2) * 50),
        Answer(audio=ID3V2 + frame(3) * 7),
    ]
    assert run() == 0

    audio = (episode(data_dir) / "public" / "voice.mp3").read_bytes()
    assert audio == frame(1) * 100 + frame(2) * 50 + frame(3) * 7
    starts = [word["start"] for word in output(data_dir, "words.json")]
    assert starts == [
        0.0,
        round(100 * SECONDS_PER_FRAME, 3),
        round(150 * SECONDS_PER_FRAME, 3),
    ]


@pytest.mark.parametrize("odd", [frame(mono=True), frame(rate_index=1)])
def test_parts_with_different_formats(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str], odd: bytes
) -> None:
    write_lines(data_dir, take(vo("aaaa"), vo("bbbb")))
    fake.answers = [Answer(), Answer(audio=odd * 5)]
    assert run() == 1
    error = error_line(capsys)
    assert "rows[0] and rows[1]" in error
    assert "spent 8 credits" in error
    assert outputs(data_dir) == {}


def test_cues(data_dir: Path, fake: Fake) -> None:
    sfx = {"type": "SFX", "text": "bang"}
    music = {"type": "MUSIC", "text": "drums"}
    write_lines(
        data_dir, take(sfx, vo("aaaa"), sfx, vo("bb"), sfx, music, vo("c"), sfx)
    )
    assert run() == 0

    timed = output(data_dir, "lines_timed.json")
    assert [row["line"] for row in timed] == list(range(8))
    ends = {row["line"]: row["end"] for row in timed if "end" in row}
    cues = {row["line"]: row["cue"] for row in timed if "cue" in row}
    assert cues == {0: 0, 2: ends[1], 4: ends[3], 5: ends[3], 7: ends[6]}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (None, "does not exist"),
        (b"{", "not valid UTF-8 JSON"),
        (b'"\xff"', "not valid UTF-8 JSON"),
        (b"[]", '"voices"'),
        (b'{"voices": {}}', '"rows"'),
        (b'{"voices": [], "rows": []}', '"voices"'),
        (take(vo("a"), "text"), "rows[1] is not an object"),  # type: ignore[arg-type]
        (take({"type": "TALK", "text": "a"}), "rows[0] has an unknown type"),
        (take({"type": [], "text": "a"}), "unknown type"),  # type: ignore[dict-item]
        (take({"type": "SFX"}), "rows[0]: text is missing"),
        (take(vo(" \n")), "rows[0]: text is missing, blank"),
        (take(vo("\ud800")), "not valid Unicode"),
        (take(vo("[sighs] [long pause]")), "rows[0]: text has only [audio tags]"),
        (take({"type": "VO", "text": "a"}), "rows[0] has no speaker"),
        (take(vo("a", "Nobody")), "rows[0]: speaker 'Nobody' has no voice ID"),
        ({"voices": {"N": ""}, "rows": [vo("a", "N")]}, "has no voice ID"),
        ({"voices": {"N": "a/../b"}, "rows": [vo("a", "N")]}, "ASCII letters"),
        ({"voices": {"N": "é1"}, "rows": [vo("a", "N")]}, "ASCII letters"),
        ({"voices": {"N": 5}, "rows": [vo("a", "N")]}, "ASCII letters"),
        (take(vo("a" * 100_001)), "rows[0]: text is over 100000 characters"),
        (take({"type": "SFX", "text": "bang"}), "no VO or LINE row"),
        (take(), "no VO or LINE row"),
    ],
)
def test_invalid_input(
    data_dir: Path,
    fake: Fake,
    capsys: pytest.CaptureFixture[str],
    content: object,
    message: str,
) -> None:
    path = episode(data_dir) / "lines.json"
    if content is None:
        path.unlink()
    elif isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(json.dumps(content), encoding="utf-8")
    assert message in refused(fake, capsys)
    assert ledger(data_dir) == []


def test_longest_text_is_accepted(data_dir: Path, fake: Fake) -> None:
    write_lines(data_dir, take(vo("a" * 100_000)))
    assert run() == 0


@pytest.mark.parametrize(
    ("serial", "name", "message"),
    [
        ("../x", "ep-01", "serial must be"),
        ("The-Door", "ep-01", "serial must be"),
        ("", "ep-01", "serial must be"),
        ("the-door\n", "ep-01", "serial must be"),
        ("the-door", "../x", "episode must be"),
        ("the-door", "ep-1", "episode must be"),
        ("the-door", "ep-01/..", "episode must be"),
        ("the-door", "ep-01\n", "episode must be"),
        ("the-door", "ep-\u0660\u0661", "episode must be"),
    ],
)
def test_bad_serial_or_episode(
    data_dir: Path,
    fake: Fake,
    capsys: pytest.CaptureFixture[str],
    serial: str,
    name: str,
    message: str,
) -> None:
    capsys.readouterr()
    assert main(["voice", serial, name]) == 1
    assert message in error_line(capsys)
    assert fake.connections == 0


def test_take_limit(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_lines(data_dir, THREE)
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", "17")
    error = refused(fake, capsys)
    assert "18 credits" in error
    assert "VOICE_MAX_CREDITS_PER_TAKE (17)" in error

    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", "18")
    assert run() == 0


def add_usage(data_dir: Path, time: datetime, credits: int) -> None:
    number = f"old-{time.isoformat()}"
    entries = [
        {"id": number, "time": time.isoformat(), "key": "x", "estimate": 1},
        {"id": number, "outcome": "bought", "credits": credits},
    ]
    with (data_dir / "voice" / "usage.jsonl").open("ab") as file:
        for entry in entries:
            file.write(json.dumps(entry).encode() + b"\n")


def test_month_limit(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_lines(data_dir, THREE)
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    add_usage(data_dir, start - timedelta(seconds=1), 1000)
    add_usage(data_dir, start, 3)
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "20")
    error = refused(fake, capsys)
    assert "18 credits" in error
    assert "17 are left" in error
    assert "ELEVENLABS_MONTHLY_CREDITS is 20" in error

    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "21")
    assert run() == 0


@pytest.mark.parametrize(
    "setting", ["VOICE_MAX_CREDITS_PER_TAKE", "ELEVENLABS_MONTHLY_CREDITS"]
)
def test_reported_cost_stops_the_next_row(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    setting: str,
) -> None:
    write_lines(data_dir, THREE)
    monkeypatch.setenv(setting, "20")
    fake.answers = [Answer(cost="7")]  # 7 + 6 + 8 = 21
    assert run() == 1
    error = error_line(capsys)
    assert setting in error
    assert "spent 7 credits" in error
    assert fake.texts == ["aaaa"]


def test_second_run_reuses_everything(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run() == 0
    first, entries = outputs(data_dir), ledger(data_dir)
    for path in (episode(data_dir) / "public").iterdir():
        path.unlink()
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", "0")
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "0")
    capsys.readouterr()

    assert run() == 0
    assert fake.connections == 2
    assert ledger(data_dir) == entries
    assert outputs(data_dir) == first
    out = capsys.readouterr().out
    assert "Credits used: 0" in out
    assert "Rows reused: 2" in out


def test_saved_rows_are_reused_by_another_episode(data_dir: Path, fake: Fake) -> None:
    assert run() == 0
    write_lines(data_dir, json.loads(SAMPLE.read_bytes()), "ep-02")
    assert run(name="ep-02") == 0
    assert fake.connections == 2


def test_recorded_credits_count_toward_the_take(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    fake.answers = [Answer(cost="10")]
    assert run() == 0
    write_lines(data_dir, take(vo("aaaa"), vo("bbbbbb")))
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", "15")
    assert "16 credits" in refused(fake, capsys)


def test_saved_body_and_key(data_dir: Path, fake: Fake) -> None:
    body = response_body("aaaa", extra="kept as received") + b"\n"
    write_lines(data_dir, take(vo("aaaa")))
    fake.answers = [Answer(body=body)]
    assert run() == 0
    identity = json.dumps(["aaaa", "fakeVoiceNarrator", "eleven_v4"])
    [path] = saved(data_dir)
    assert path.name == f"{hashlib.sha256(identity.encode()).hexdigest()}.json"
    assert path.read_bytes() == body


def test_only_changed_rows_are_bought(data_dir: Path, fake: Fake) -> None:
    rows = [vo("aaaa"), vo("bbbb", "Mira"), vo("cccc")]
    write_lines(data_dir, take(*rows))
    assert run() == 0

    fake.sent.clear()
    write_lines(data_dir, take(rows[0], rows[1], vo("changed")))
    assert run() == 0
    assert fake.texts == ["changed"]

    fake.sent.clear()
    document = take(*rows)
    document["voices"]["Mira"] = "fakeVoiceOther"
    write_lines(data_dir, document)
    assert run() == 0
    assert [(s.voice_id, s.text) for s in fake.sent] == [("fakeVoiceOther", "bbbb")]


@pytest.mark.parametrize(
    ("header", "credits", "estimated"),
    [
        ("9", 9, False),
        ("0", 0, False),
        (None, 4, True),
        ("-1", 4, True),
        ("1.5", 4, True),
        ("many", 4, True),
    ],
)
def test_recorded_cost(
    data_dir: Path, fake: Fake, header: str | None, credits: int, estimated: bool
) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    fake.answers = [Answer(cost=header)]
    assert run() == 0
    sent, outcome = ledger(data_dir)
    assert sent["estimate"] == 4
    assert outcome["id"] == sent["id"]
    assert outcome["outcome"] == "bought"
    assert outcome["credits"] == credits
    assert outcome.get("estimated", False) is estimated


def test_failed_row_stops_the_run(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    write_lines(data_dir, take(vo("old")))
    assert run() == 0
    before = outputs(data_dir)
    write_lines(data_dir, THREE)
    fake.sent.clear()
    body = b'{"detail": {"status": "voice_not_found", "message": "SECRET BODY"}}'
    fake.answers = [Answer(), Answer(status=400, body=body)]
    capsys.readouterr()

    assert run() == 1
    error = error_line(capsys)
    assert "rows[1]" in error
    assert "HTTP 400 voice_not_found" in error
    assert "SECRET BODY" not in error
    assert "spent 4 credits" in error
    assert fake.texts == ["aaaa", "bbbbbb"]
    assert len(saved(data_dir)) == 2  # "old" and row 0
    assert outputs(data_dir) == before

    fake.sent.clear()
    assert run() == 0
    assert fake.texts == ["bbbbbb", "cccccccc"]


@pytest.mark.parametrize(
    "answer",
    [
        Answer(send_error=TimeoutError("timed out")),
        Answer(send_error=ConnectionResetError()),
        Answer(status=500),
        Answer(status=408),
        Answer(status=302),
        Answer(read_error=IncompleteRead(b"{")),
    ],
    ids=["timeout", "dropped", "500", "408", "302", "partial"],
)
def test_unknown_outcome(
    data_dir: Path,
    fake: Fake,
    capsys: pytest.CaptureFixture[str],
    answer: Answer,
) -> None:
    write_lines(data_dir, THREE)
    fake.answers = [Answer(), answer]
    assert run() == 1
    assert "may have been spent" in error_line(capsys)
    assert fake.connections == 2
    assert outcomes(data_dir) == [("bought", 4), ("unknown", 6)]
    assert ledger(data_dir)[-1]["estimated"] is True

    error = refused(fake, capsys)
    assert "rows[1]" in error
    assert "--resend" in error

    fake.sent.clear()
    assert run("--resend") == 0
    assert fake.texts == ["bbbbbb", "cccccccc"]


def test_unknown_outcome_with_a_reported_cost(data_dir: Path, fake: Fake) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    fake.answers = [Answer(status=503, cost="3")]
    assert run() == 1
    assert outcomes(data_dir) == [("unknown", 3)]


def test_resend_keeps_the_credit_checks(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    fake.answers = [Answer(status=500)]
    assert run() == 1
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "7")
    assert "ELEVENLABS_MONTHLY_CREDITS" in refused(fake, capsys, "--resend")


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        (Answer(connect_error=OSError("unreachable")), "not sent"),
        (Answer(connect_error=TimeoutError()), "not sent"),
        (Answer(status=401), "rejected"),
        (Answer(status=429, body=b"not json"), "rejected"),
        (Answer(status=400, read_error=OSError("cut")), "rejected"),
    ],
    ids=["no route", "connect timeout", "401", "429", "400 cut off"],
)
def test_free_failures_may_be_retried(
    data_dir: Path, fake: Fake, answer: Answer, outcome: str
) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    fake.answers = [answer]
    assert run() == 1
    assert fake.connections == 1
    assert outcomes(data_dir) == [(outcome, 0)]
    assert run() == 0


def test_rejected_with_a_reported_cost(data_dir: Path, fake: Fake) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    fake.answers = [Answer(status=422, cost="2")]
    assert run() == 1
    assert outcomes(data_dir) == [("rejected", 2)]


class Wire:
    """A socket in memory: what was sent, and a canned answer."""

    def __init__(self, answer: bytes) -> None:
        self.answer = answer
        self.sent = b""

    def sendall(self, data: bytes) -> None:
        self.sent += data

    def makefile(self, mode: str) -> BytesIO:
        return BytesIO(self.answer)

    def close(self) -> None:
        pass


@pytest.mark.parametrize(
    ("answer", "outcome", "cost"),
    [
        (b"200 OK\r\nCharacter-Cost: 7\r\nContent-Length: 2\r\n\r\n{}", "bought", 7),
        (b"200 OK\r\ncharacter-cost: 7\r\nContent-Length: 9\r\n\r\n{}", "unknown", 7),
        (b"307 Moved\r\nLocation: https://x/\r\n\r\n", "unknown", None),
    ],
    ids=["full body", "partial body", "redirect"],
)
def test_request_over_http_client(
    monkeypatch: pytest.MonkeyPatch, answer: bytes, outcome: str, cost: int | None
) -> None:
    wire = Wire(b"HTTP/1.1 " + answer)

    class Offline(HTTPSConnection):
        def connect(self) -> None:
            self.sock = wire

    monkeypatch.setattr(elevenlabs, "HTTPSConnection", Offline)
    reply = elevenlabs.request_speech(API_KEY, "fakeVoice", "Hi")

    assert (reply.outcome, reply.cost) == (outcome, cost)
    assert wire.sent.count(b"POST /v1/text-to-speech/fakeVoice/with-timestamps") == 1
    assert f"xi-api-key: {API_KEY}".encode() in wire.sent


def test_entry_is_on_disk_before_the_request(data_dir: Path, fake: Fake) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    seen: list[list[dict[str, Any]]] = []
    fake.on_request = lambda: seen.append(ledger(data_dir))
    assert run() == 0
    [[entry]] = seen
    assert entry["estimate"] == 4
    assert "outcome" not in entry
    assert datetime.fromisoformat(entry["time"]).utcoffset() == timedelta(0)


def test_entry_without_an_outcome(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_lines(data_dir, take(vo("aaaa")))
    assert run() == 0
    # As after a crash: only the first entry, and no saved response.
    path = data_dir / "voice" / "usage.jsonl"
    path.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
    for response in saved(data_dir):
        response.unlink()
    assert "--resend" in refused(fake, capsys)

    write_lines(data_dir, take(vo("bbbbbb")))
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "9")
    assert "5 are left" in refused(fake, capsys)


def broken_alignment(**changes: object) -> bytes:
    return response_body("aaaa", alignment=alignment("aaaa") | changes)


@pytest.mark.parametrize(
    "body",
    [
        response_body("aaaa", alignment=None),
        response_body("aaaa", alignment=[]),
        broken_alignment(characters=None),
        broken_alignment(characters=["a"]),
        broken_alignment(characters=[1, 2, 3, 4]),
        broken_alignment(characters=[" "] * 4),
        broken_alignment(character_start_times_seconds=[0, 0, 0, -1]),
        broken_alignment(character_start_times_seconds=[0, 0, 0, float("nan")]),
        broken_alignment(character_end_times_seconds=[0, 0, 0, float("inf")]),
        broken_alignment(character_end_times_seconds=[0, 0, 0, "1"]),
        broken_alignment(character_end_times_seconds=[0, 0, 0, 10**400]),
        broken_alignment(character_start_times_seconds=[1, 1, 1, 1]),
        response_body("aaaa", audio=b""),
        response_body("aaaa", audio=b"not audio at all"),
        response_body("aaaa", audio=info_frame()),
        response_body("aaaa", audio=frame()[:-1]),
        response_body("aaaa", audio_base64="%%%"),
        response_body("aaaa", audio_base64=None),
        b"{}",
        b"<html>",
    ],
)
def test_unusable_response(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str], body: bytes
) -> None:
    write_lines(data_dir, take(vo("aaaa"), vo("bbbbbb")))
    fake.answers = [Answer(body=body, cost="5")]
    assert run() == 1
    assert "credits were spent" in error_line(capsys)
    assert fake.texts == ["aaaa"]
    assert outcomes(data_dir) == [("bought", 5)]
    assert [path.read_bytes() for path in saved(data_dir)] == [body]
    assert outputs(data_dir) == {}

    assert "--resend" in refused(fake, capsys)
    assert run("--resend") == 0


@pytest.mark.parametrize(
    "line",
    [
        b"garbage\n",
        b"\n",
        b"[]\n",
        b'{"id": "a"}\n',
        b'{"id": "a", "outcome": "bought", "credits": 1}\n',
        b'{"id": "a", "time": "2026-01-01", "key": "k", "estimate": 1}\n',
        b'{"id": "a", "time": "2026-01-01T00:00:00Z", "key": "k", "estimate": -1}\n',
        b'{"id": "a", "time": "2026-01-01T00:00:00Z", "key": "k", "estimate": 1}',
    ],
)
def test_damaged_ledger(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str], line: bytes
) -> None:
    add_usage(data_dir, datetime.now(UTC), 1)
    path = data_dir / "voice" / "usage.jsonl"
    path.write_bytes(path.read_bytes() + line)
    error = refused(fake, capsys)
    assert str(path) in error
    assert "line 3" in error


HOLDER = """
import socket, sys, time
from content_factory import elevenlabs
from content_factory.cli import main

class Hang:
    def __init__(self, *args, **kwargs): pass
    def connect(self):
        print("locked", flush=True)
        time.sleep(120)

def refuse(*args, **kwargs):
    raise SystemExit("network")

socket.socket.connect = socket.getaddrinfo = refuse
elevenlabs.HTTPSConnection = Hang
main(["voice", "the-door", "ep-01"])
"""


def test_one_run_at_a_time(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLDER], stdout=subprocess.PIPE, text=True
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline() == "locked\n"
        assert "another voice run" in refused(fake, capsys)
    finally:
        holder.kill()
        holder.communicate()
    # The holder died between its first ledger entry and the outcome.
    assert run("--resend") == 0


@pytest.mark.parametrize(
    "answer",
    [
        Answer(),
        Answer(connect_error=OSError(API_KEY)),
        Answer(send_error=ValueError(f"Invalid header value {API_KEY!r}")),
        Answer(status=401, body=json.dumps({"detail": {"status": API_KEY}}).encode()),
        Answer(status=500, body=API_KEY.encode()),
        Answer(read_error=OSError(API_KEY)),
        Answer(body=b"{}"),
    ],
    ids=["success", "connect", "send", "4xx", "5xx", "read", "unusable"],
)
def test_key_is_never_shown_or_stored(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str], answer: Answer
) -> None:
    fake.answers = [answer]
    run()
    captured = capsys.readouterr()
    assert API_KEY not in captured.out + captured.err
    for path in data_dir.rglob("*"):
        if path.is_file():
            assert API_KEY.encode() not in path.read_bytes()


@pytest.mark.parametrize("key", ["sk_abc\ndef", "sk_abcé", "sk_abc def"])
def test_invalid_key(
    data_dir: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    key: str,
) -> None:
    monkeypatch.setenv("ELEVENLABS_API_KEY", key)
    error = refused(fake, capsys)
    assert "ELEVENLABS_API_KEY" in error
    assert "abc" not in error


def test_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["voice", "--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    for name in ("serial", "episode", "--resend"):
        assert name in out


def test_voice_folder_is_created_when_missing(data_dir: Path, fake: Fake) -> None:
    (data_dir / "voice").rmdir()
    assert run() == 0
    assert (data_dir / "voice" / "usage.jsonl").is_file()


def test_failed_write_reports_spent_credits(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    (episode(data_dir) / "public").write_text("in the way")
    assert run() == 1
    assert "spent 24 credits" in error_line(capsys)
