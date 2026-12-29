"""The sound cues of an episode: the plan, the sources, the limits and the files."""

import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fakes import Fake, result, run
from sound_fakes import (
    AUTHOR,
    CC0,
    ELEVENLABS_KEY,
    FREESOUND_KEY,
    TITLE,
    Eleven,
    Reply,
    Sounds,
    connect,
    found,
    mp3,
    wav,
)
from test_voice import vo

from content_factory import agent_run, ffmpeg, freesound, sound_buying
from content_factory.agent_run import run_role
from content_factory.errors import VoiceError
from content_factory.ledger import Ledger
from content_factory.pipeline import episode_sounds
from content_factory.pipeline.episode_sounds import EpisodeSounds
from content_factory.pipeline.ports import EpisodeBrief, UnknownPurchase
from content_factory.pipeline.sfx_plan import Cue, FindCue, LibraryCue, MadeCue
from content_factory.pipeline.sound_library import SoundLibrary
from content_factory.pipeline.sound_producer import RoleSoundProducer
from content_factory.production.claude_agent import ClaudeAgent
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import InvalidAgentResult, StepFailed
from content_factory.sound_buying import buy_sounds
from content_factory.voice import voice

RESERVE = 200  # of a sound of up to 2.5 seconds


class Died(BaseException):
    """The process ends here; nothing may catch it."""


def die(*args: object, **kwargs: object) -> None:
    raise Died


@dataclass
class Planner:
    plan: list[Cue] = field(default_factory=list)
    calls: int = 0

    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]:
        self.calls += 1
        return tuple(self.plan)


@dataclass
class Studio:
    """A data folder, one planner and the fake services."""

    data_dir: Path
    eleven: Eleven
    web: Sounds
    planner: Planner = field(default_factory=Planner)

    def paths(self, episode: str = "ep-01") -> EpisodePaths:
        return EpisodePaths(self.data_dir, "fox", episode)

    def brief(self, episode: str = "ep-01", feedback: str = "") -> EpisodeBrief:
        design = Design(self.data_dir / "designs" / "v6", ("render",))
        return EpisodeBrief(self.paths(episode), design, feedback)

    def cues(self, *texts: str, episode: str = "ep-01") -> None:
        """An episode with one spoken row and then these sound cues."""
        paths = self.paths(episode)
        rows = [vo("Hello."), *({"type": "SFX", "text": text} for text in texts)]
        write(paths.lines, {"voices": {"Narrator": "fakeVoice"}, "rows": rows})
        write(paths.public / "lines_timed.json", rows)

    def make(
        self, *rebuy: str, episode: str = "ep-01", feedback: str = ""
    ) -> list[dict[str, Any]]:
        sounds = EpisodeSounds(
            self.planner, self.data_dir, freesound.Freesound(), buy_sounds
        )
        sounds.make(self.brief(episode, feedback), frozenset(rebuy))
        listed: list[dict[str, Any]] = json.loads(
            self.paths(episode).sfx_cues.read_bytes()
        )
        return listed

    def library(self) -> list[str]:
        folder = self.data_dir / "sfx"
        return sorted(path.name for path in folder.glob("*"))

    def ledger(self) -> Ledger:
        return Ledger(self.data_dir / "voice" / "usage.jsonl")


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def place(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def find(row: int, name: str = "door", seconds: float = 2.0) -> FindCue:
    return FindCue(row, name, f"the sound of a {name}", seconds)


@pytest.fixture
def studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Studio:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    eleven, web = connect(monkeypatch, data_dir=str(data_dir))
    return Studio(data_dir, eleven, web)


def test_each_source_fills_its_cue(studio: Studio) -> None:
    studio.cues("wind", "bang", "door", "owl")
    place(studio.data_dir / "sfx" / "wind.wav", wav())
    place(studio.paths().episode / "made" / "bang.wav", wav(0.2))
    studio.web.results["door"] = [found()]
    studio.planner.plan = [
        LibraryCue(1, "wind.wav"),
        MadeCue(2, "made/bang.wav"),
        find(3),
        find(4, "owl"),
    ]

    listed = studio.make()

    assert [(each["row"], each["source"]) for each in listed] == [
        (1, "library"),
        (2, "code"),
        (3, "freesound"),
        (4, "elevenlabs"),
    ]
    for each in listed:
        assert each["file"].startswith("public/sfx/")
        assert (studio.paths().episode / each["file"]).is_file()
    assert [sent["text"] for sent in studio.eleven.sounds] == ["the sound of a owl"]
    assert studio.eleven.sounds[0]["duration_seconds"] == 2.0
    assert studio.eleven.sounds[0]["model_id"] == "eleven_text_to_sound_v3"


def test_every_new_sound_says_where_it_is_from(studio: Studio) -> None:
    studio.cues("bang", "door", "owl")
    place(studio.paths().episode / "bang.wav", wav())
    studio.web.results["door"] = [found(31)]
    studio.planner.plan = [MadeCue(1, "bang.wav"), find(2), find(3, "owl")]

    studio.make()

    sounds = [name for name in studio.library() if not name.endswith(".json")]
    about = {}
    for name in sounds:
        metadata = json.loads((studio.data_dir / "sfx" / f"{name}.json").read_bytes())
        about[metadata["source"]] = metadata
    assert about["code"]["licence"] == "own"
    assert about["freesound"]["licence"] == "CC0"
    assert about["freesound"]["url"] == "https://freesound.org/s/31/"
    assert about["freesound"]["description"] == "door"
    assert "freesound-31.mp3" in sounds
    assert about["elevenlabs"]["licence"]
    assert about["elevenlabs"]["labels"] == ["elevenlabs"]
    assert about["code"]["labels"] == about["freesound"]["labels"] == []
    saved = b"".join(
        path.read_bytes() for path in studio.data_dir.rglob("*") if path.is_file()
    )
    assert TITLE.encode() not in saved and AUTHOR.encode() not in saved


def test_an_existing_sound_of_the_same_name_is_not_overwritten(
    studio: Studio,
) -> None:
    studio.cues("door")
    place(studio.data_dir / "sfx" / "freesound-7.mp3", mp3(5))
    studio.web.results["door"] = [found()]
    studio.planner.plan = [find(1)]

    with pytest.raises(StepFailed, match="already exists with other content"):
        studio.make()

    assert (studio.data_dir / "sfx" / "freesound-7.mp3").read_bytes() == mp3(5)
    assert studio.library() == ["freesound-7.mp3"]


# The plan


@pytest.mark.parametrize(
    "plan",
    [
        [find(1)],
        [find(1), find(2), find(3)],
        [find(1), find(2), find(2)],
        [MadeCue(1, "../../outside.wav"), find(2)],
        [MadeCue(1, "{data}/outside.wav"), find(2)],
        [LibraryCue(1, "../outside.wav"), find(2)],
        [LibraryCue(1, "sub/inner.wav"), find(2)],
        [LibraryCue(1, "text.wav"), find(2)],
        [find(1, seconds=31), find(2)],
        [find(1, seconds=0.4), find(2)],
    ],
    ids=[
        "missing",
        "extra",
        "duplicate",
        "relative",
        "absolute",
        "library",
        "nested",
        "not audio",
        "long",
        "short",
    ],
)
def test_a_wrong_plan_is_refused_before_any_request(
    studio: Studio, plan: list[Cue]
) -> None:
    studio.cues("bang", "door")
    for name in ("outside.wav", "sfx/sub/inner.wav", "serials/fox/outside.wav"):
        place(studio.data_dir / name, wav())
    place(studio.data_dir / "sfx" / "text.wav", b"not a sound")
    studio.planner.plan = [
        MadeCue(cue.row, cue.file.replace("{data}", str(studio.data_dir)))
        if isinstance(cue, MadeCue)
        else cue
        for cue in plan
    ]

    with pytest.raises(InvalidAgentResult):
        studio.make()

    assert studio.web.requests == [] and studio.eleven.sounds == []
    assert not (studio.paths().run / "sfx-plan.json").exists()


def link_folder(link: Path, target: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link)


def test_a_file_behind_a_link_is_refused(studio: Studio, tmp_path: Path) -> None:
    studio.cues("bang")
    place(tmp_path / "elsewhere" / "bang.wav", wav())
    link_folder(studio.paths().episode / "made", tmp_path / "elsewhere")
    studio.planner.plan = [MadeCue(1, "made/bang.wav")]

    with pytest.raises(InvalidAgentResult):
        studio.make()


def test_a_linked_library_file_is_refused(studio: Studio, tmp_path: Path) -> None:
    place(tmp_path / "bang.wav", wav())
    folder = studio.data_dir / "sfx"
    folder.mkdir()
    try:
        os.symlink(tmp_path / "bang.wav", folder / "bang.wav")
    except OSError:
        pytest.skip("this account cannot make file links")
    assert SoundLibrary(folder).file("bang.wav") is None


def test_the_same_inputs_use_the_saved_plan(studio: Studio) -> None:
    studio.cues("door")
    studio.planner.plan = [find(1)]
    studio.make()

    studio.planner.plan = [find(1, "other")]
    studio.make()
    assert (studio.planner.calls, len(studio.eleven.sounds)) == (1, 1)

    studio.make(feedback="louder")
    assert studio.planner.calls == 2


def test_a_plan_whose_file_is_gone_is_made_again(studio: Studio) -> None:
    studio.cues("wind")
    place(studio.data_dir / "sfx" / "wind.wav", wav())
    place(studio.data_dir / "sfx" / "gust.wav", wav(0.2))
    studio.planner.plan = [LibraryCue(1, "wind.wav")]
    studio.make()

    (studio.data_dir / "sfx" / "wind.wav").unlink()
    studio.planner.plan = [LibraryCue(1, "gust.wav")]

    assert studio.make()[0]["file"] == "public/sfx/gust.wav"
    assert studio.planner.calls == 2


# Freesound


def test_a_found_sound_is_not_bought(studio: Studio) -> None:
    studio.cues("door")
    studio.web.results["door"] = [
        found(1, duration=1.9),
        found(2, duration=10.5),
        found(3, licence="http://creativecommons.org/publicdomain/zero/1.0/"),
    ]
    studio.planner.plan = [find(1)]

    studio.make()

    assert studio.eleven.sounds == []
    assert "freesound-3.mp3" in studio.library()
    (search,) = studio.web.searches
    assert search["filter"] == [f'license:"{CC0}"']
    host, _, headers = studio.web.requests[0]
    assert host == "freesound.org"
    assert headers == {"Authorization": f"Token {FREESOUND_KEY}"}
    ((host, _, headers),) = studio.web.downloads
    assert host == "cdn.freesound.org" and headers == {}


def test_without_a_key_freesound_is_not_asked(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FREESOUND_API_KEY")
    studio.cues("door")
    studio.planner.plan = [find(1)]

    studio.make()

    assert studio.web.requests == []
    assert len(studio.eleven.sounds) == 1


def test_a_sound_that_is_not_cc0_is_never_downloaded(studio: Studio) -> None:
    studio.cues("door")
    studio.web.results["door"] = [found(licence="Attribution")]
    studio.planner.plan = [find(1)]

    studio.make()

    assert studio.web.downloads == []
    assert len(studio.eleven.sounds) == 1


@pytest.mark.parametrize(
    "broken",
    [
        {"search_reply": Reply(error=OSError("down"))},
        {"search_reply": Reply(status=401)},
        {"search_reply": Reply(body=b"not json")},
        {"download_reply": Reply(status=302, headers={"location": "https://x.test"})},
        {"download_reply": Reply(body=b"not audio")},
        {"download_reply": Reply(headers={"content-length": "999999"})},
    ],
    ids=["network", "key", "bad", "redirect", "not audio", "cut off"],
)
def test_a_freesound_fault_fails_the_step_and_buys_nothing(
    studio: Studio, broken: dict[str, Reply]
) -> None:
    studio.cues("door", "owl")
    studio.web.results["door"] = [found()]
    studio.planner.plan = [find(1), find(2, "owl")]
    for name, reply in broken.items():
        setattr(studio.web, name, reply)

    with pytest.raises(StepFailed, match=r"rows\[1\] \(door\)"):
        studio.make()

    assert studio.eleven.sounds == []
    assert studio.library() == []


@pytest.mark.parametrize(
    "url",
    [
        "https://freesound.org.example.test/7.mp3",
        "http://freesound.org/7.mp3",
        "https://user@freesound.org/7.mp3",
    ],
)
def test_a_preview_elsewhere_is_refused(studio: Studio, url: str) -> None:
    studio.cues("door")
    studio.web.results["door"] = [found(url=url)]
    studio.planner.plan = [find(1)]

    with pytest.raises(StepFailed, match="preview address"):
        studio.make()

    assert studio.web.downloads == [] and studio.library() == []


def test_a_preview_that_is_too_large_is_refused(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(freesound, "SOUND_LIMIT", 100)
    studio.cues("door")
    studio.web.results["door"] = [found()]
    studio.planner.plan = [find(1)]

    with pytest.raises(StepFailed, match="more than 100 bytes"):
        studio.make()

    assert studio.library() == [] and studio.eleven.sounds == []


# Limits


def spend(studio: Studio, episode: str | None, *, finished: bool = True) -> None:
    """One earlier request of 200 credits, for another key."""
    (studio.data_dir / "voice").mkdir(exist_ok=True)
    ledger = studio.ledger()
    number = ledger.start("earlier", RESERVE, episode)
    if finished:
        ledger.finish(number, "bought", RESERVE, False)


@pytest.mark.parametrize("finished", [True, False], ids=["bought", "unknown"])
def test_the_episode_limit_counts_every_request_of_the_episode(
    studio: Studio, monkeypatch: pytest.MonkeyPatch, finished: bool
) -> None:
    studio.cues("door", "owl")
    studio.planner.plan = [find(1), find(2, "owl")]
    spend(studio, "fox/ep-01", finished=finished)
    spend(studio, "fox/ep-02")

    monkeypatch.setenv("SFX_MAX_CREDITS_PER_EPISODE", str(3 * RESERVE - 1))
    with pytest.raises(VoiceError, match=r"rows\[1\], rows\[2\] need 400"):
        studio.make()
    assert studio.eleven.sounds == []

    monkeypatch.setenv("SFX_MAX_CREDITS_PER_EPISODE", str(3 * RESERVE))
    studio.make()
    assert len(studio.eleven.sounds) == 2


def test_voice_and_sounds_share_the_month(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    studio.cues("door")
    studio.planner.plan = [find(1)]
    text = len("Hello.")
    voice("fox", "ep-01", resend=False)

    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", str(text + RESERVE - 1))
    with pytest.raises(VoiceError, match="ELEVENLABS_MONTHLY_CREDITS"):
        studio.make()
    assert studio.eleven.sounds == []

    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", str(text + RESERVE))
    studio.make()
    studio.cues(episode="ep-02")
    write(
        studio.paths("ep-02").lines,
        {"voices": {"Narrator": "fakeVoice"}, "rows": [vo("Again.")]},
    )
    with pytest.raises(VoiceError, match="left this month"):
        voice("fox", "ep-02", resend=False)
    assert studio.eleven.speech == ["Hello."]


@pytest.mark.parametrize(
    ("reported", "counted"), [(None, 200), ("50", 200), ("321", 321)]
)
def test_the_reserve_or_a_higher_cost_is_counted(
    studio: Studio, reported: str | None, counted: int
) -> None:
    headers = {} if reported is None else {"character-cost": reported}
    studio.eleven.sound_replies = [Reply(headers=headers)]
    studio.cues("door")
    studio.planner.plan = [find(1)]

    studio.make()

    assert studio.ledger().episode_credits("fox/ep-01") == counted


def test_the_reserve_grows_with_the_length(studio: Studio) -> None:
    studio.cues("door")
    studio.planner.plan = [find(1, seconds=10.01)]
    studio.make()
    assert studio.ledger().month_credits() == 801


def test_one_sound_is_bought_once(studio: Studio) -> None:
    studio.cues("door", "door again")
    studio.planner.plan = [find(1), find(2)]
    first = studio.make()
    assert first[0]["file"] == first[1]["file"]

    studio.make(feedback="again")
    studio.cues("door", "door again", episode="ep-02")
    studio.make(episode="ep-02")
    for path in (studio.data_dir / "sfx").glob("*"):
        path.unlink()
    studio.make(feedback="once more")

    assert len(studio.eleven.sounds) == 1
    assert len(studio.library()) == 2


# Unknown outcomes and crashes


def test_an_approved_run_keeps_the_prompts_when_a_file_is_gone(
    studio: Studio,
) -> None:
    studio.cues("wind", "door")
    place(studio.data_dir / "sfx" / "wind.wav", wav())
    place(studio.data_dir / "sfx" / "gust.wav", wav(0.2))
    studio.planner.plan = [LibraryCue(1, "wind.wav"), find(2)]
    studio.eleven.sound_replies = [Reply(error=TimeoutError())]
    with pytest.raises(UnknownPurchase) as unknown:
        studio.make()

    (studio.data_dir / "sfx" / "wind.wav").unlink()
    studio.planner.plan = [LibraryCue(1, "gust.wav"), find(2, "reworded")]
    listed = studio.make(*unknown.value.requests, feedback="for the animation")

    assert listed[0]["file"] == "public/sfx/gust.wav"
    sent = [each["text"] for each in studio.eleven.sounds]
    assert sent == ["the sound of a door"] * 2


def test_without_ffmpeg_nothing_is_bought(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing() -> None:
        raise ffmpeg.ToolMissingError("ffprobe is not on PATH")

    monkeypatch.setattr(ffmpeg, "find_tools", missing)
    studio.cues("door")
    studio.planner.plan = [find(1)]

    with pytest.raises(StepFailed, match="ffprobe is not on PATH"):
        studio.make()

    assert studio.eleven.sounds == []


def test_an_unknown_sound_is_sent_again_only_when_approved(studio: Studio) -> None:
    studio.cues("door")
    studio.planner.plan = [find(1)]
    studio.eleven.sound_replies = [
        Reply(error=TimeoutError()),
        Reply(body=b"not audio"),
    ]

    with pytest.raises(UnknownPurchase) as first:
        studio.make()
    with pytest.raises(UnknownPurchase) as again:
        studio.make()
    assert again.value.requests == first.value.requests
    assert len(studio.eleven.sounds) == 1

    with pytest.raises(UnknownPurchase) as second:
        studio.make(*first.value.requests)
    assert len(second.value.requests) == 2
    with pytest.raises(UnknownPurchase):
        studio.make(*first.value.requests)
    assert len(studio.eleven.sounds) == 2

    studio.make(*second.value.requests)
    assert len(studio.eleven.sounds) == 3


@pytest.mark.parametrize(
    ("reply", "message"),
    [(Reply(status=422), "rejected"), (Reply(status=500), None)],
)
def test_a_refused_or_broken_answer(
    studio: Studio, reply: Reply, message: str | None
) -> None:
    studio.cues("door")
    studio.planner.plan = [find(1)]
    studio.eleven.sound_replies = [reply]

    if message is None:
        with pytest.raises(UnknownPurchase):
            studio.make()
    else:
        with pytest.raises(VoiceError, match=message):
            studio.make()


@pytest.mark.parametrize(
    ("module", "name", "unknown"),
    [
        (None, "", True),  # after the ledger line, as the request is sent
        (sound_buying, "write_atomically", True),  # after the response
        (SoundLibrary, "add", False),  # after the response is saved
        (episode_sounds, "_write", False),  # before sfx_cues.json
    ],
    ids=["sent", "answered", "saved", "listing"],
)
def test_a_crash_never_sends_a_sound_twice(
    studio: Studio,
    monkeypatch: pytest.MonkeyPatch,
    module: object,
    name: str,
    unknown: bool,
) -> None:
    studio.cues("door")
    studio.planner.plan = [find(1)]
    with monkeypatch.context() as patch:
        if module is None:
            patch.setattr(studio.eleven, "on_request", die)
        else:
            patch.setattr(module, name, die)
        with pytest.raises(Died):
            studio.make()
    studio.eleven.on_request = lambda: None

    if unknown:
        with pytest.raises(UnknownPurchase):
            studio.make()
    else:
        studio.make()

    assert len(studio.eleven.sounds) == 1


# The agent


def test_no_agent_sees_a_key(
    studio: Studio, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    studio.cues("door")
    place(studio.data_dir / "policy" / "content.md", b"An invented rule.")
    place(studio.paths().script, b"The shot table.")
    place(studio.paths().public / "words.json", b"[]")
    sound = {
        "row": 1,
        "kind": "find",
        "file": "",
        "query": "door",
        "prompt": "a door",
        "seconds": 2,
    }
    fake.set(
        run(result(structured_output={"retake": False, "reason": ""})),
        run(result(structured_output={"rows": [{"row": 0, "text": "Hello!"}]})),
        run(result(structured_output={"sounds": [sound]})),
    )
    agents = partial(ClaudeAgent, run_role, data_dir=studio.data_dir)
    producer = RoleSoundProducer(agents)

    assert producer.judge_take(studio.brief()) is None
    assert producer.revise_lines(studio.brief(feedback="slower")) == {0: "Hello!"}
    assert producer.plan_sfx(studio.brief(feedback="louder")) == (
        FindCue(1, "door", "a door", 2),
    )

    judged, revised, planned = fake.runs()
    assert "You cannot hear the audio" in judged["stdin"]
    assert "slower" in revised["stdin"]
    assert "louder" in planned["stdin"]
    assert "never write to the library" in planned["stdin"]
    assert "You have no API key" in planned["stdin"]
    seen = json.dumps(fake.calls())
    assert ELEVENLABS_KEY not in seen and FREESOUND_KEY not in seen


@pytest.mark.parametrize(
    ("method", "answer"),
    [
        ("judge_take", {"retake": True, "reason": " "}),
        ("revise_lines", {"rows": [{"row": 0, "text": "a"}] * 2}),
    ],
)
def test_an_unusable_answer_of_the_producer(
    studio: Studio,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    answer: dict[str, Any],
) -> None:
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    studio.cues()
    place(studio.data_dir / "policy" / "content.md", b"An invented rule.")
    place(studio.paths().script, b"The shot table.")
    place(studio.paths().public / "words.json", b"[]")
    fake.set(run(result(structured_output=answer)))
    agents = partial(ClaudeAgent, run_role, data_dir=studio.data_dir)

    with pytest.raises(InvalidAgentResult):
        getattr(RoleSoundProducer(agents), method)(studio.brief())


def test_an_agent_that_edits_the_lines_is_undone(
    studio: Studio, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    studio.cues()
    place(studio.data_dir / "policy" / "content.md", b"An invented rule.")
    before = studio.paths().lines.read_bytes()
    edit = run(result(structured_output={"rows": []}), writes={"lines.json": "{}"})
    fake.set(edit)
    agents = partial(ClaudeAgent, run_role, data_dir=studio.data_dir)

    with pytest.raises(InvalidAgentResult, match="changed lines.json itself"):
        RoleSoundProducer(agents).revise_lines(studio.brief())

    assert studio.paths().lines.read_bytes() == before
