"""Casting, retakes and paid requests in the pipeline, with the real voice and
sound services on fake connections."""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, ClassVar

import pytest
from pipeline_fakes import VOICE_NAME, Factory, FakeRoles, vision_text
from sound_fakes import FREESOUND_KEY, Eleven, Reply, Sounds, connect, found, wav

from content_factory import freesound, voice
from content_factory.lines import Row
from content_factory.pipeline import voice_service
from content_factory.pipeline.delivery import change_problem, words
from content_factory.pipeline.episode_sounds import EpisodeSounds
from content_factory.pipeline.ports import (
    EpisodeBrief,
    Services,
    UnusableVision,
)
from content_factory.pipeline.script_checks import ScriptChecks
from content_factory.pipeline.sfx_plan import Cue, FindCue, LibraryCue, MadeCue
from content_factory.pipeline.vision_document import VisionDocument
from content_factory.pipeline.voice_list import SerialCasting, read_voice_list
from content_factory.pipeline.voice_service import LedgerVoice
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import StepFailed
from content_factory.settings import Secret
from content_factory.sound_buying import buy_sounds

ROWS = [
    {"type": "VO", "speaker": "Narrator", "text": "Hello there."},
    {"type": "VO", "speaker": "Narrator", "text": "We're 1.5 miles on."},
]
FIRST_TAKE = [row["text"] for row in ROWS]


class Died(BaseException):
    """The process ends here; nothing may catch it."""


class Roles(FakeRoles):
    """Writes these rows; plans one bought sound for each cue."""

    rows: ClassVar[list[dict[str, str]]] = ROWS

    def write(self, brief: EpisodeBrief) -> None:
        super().write(brief)
        brief.paths.lines.write_text(
            json.dumps({"voices": {"Narrator": "fakeVoice"}, "rows": self.rows}),
            encoding="utf-8",
        )

    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]:
        self.world.call("plan_sfx", brief.paths.episode_id, feedback=brief.feedback)
        rows = enumerate(self.rows)
        return tuple(
            FindCue(line, row["text"], row["text"], 2)
            for line, row in rows
            if row["type"] == "SFX"
        )


class Studio(Factory):
    def __init__(self, database: Secret, folder: Path, eleven: Eleven) -> None:
        super().__init__(database, folder)
        self.eleven = eleven
        self.roles = Roles(self.world)
        # Only episode 1 is followed.
        self.world.answers["write:ep-02"] = [StepFailed("enough")]

    def pipeline_services(self, **changes: Any) -> Services:
        casting = SerialCasting(self.data_dir)
        return super().pipeline_services(
            voice=LedgerVoice(casting),
            sounds=EpisodeSounds(
                self.roles, self.data_dir, freesound.Freesound(), buy_sounds
            ),
            **changes,
        )

    @property
    def paths(self) -> EpisodePaths:
        return EpisodePaths(self.data_dir, "fox", "ep-01")

    def produce(self) -> None:
        self.approve_vision()
        self.run()

    def questions(self) -> list[str]:
        """The open decisions about episode 1."""
        return [
            each.reason
            for each in self.open_decisions()
            if "The step failed: enough" not in each.reason
        ]

    def question(self) -> str:
        (reason, *others) = self.questions()
        assert not others
        return reason

    def spoken(self) -> list[str]:
        rows = json.loads(self.paths.lines.read_bytes())["rows"]
        return [row["text"] for row in rows if "speaker" in row]


@pytest.fixture
def studio(database: Secret, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Studio:
    data_dir = tmp_path / "data"
    eleven, _ = connect(monkeypatch, data_dir=str(data_dir))
    monkeypatch.delenv("FREESOUND_API_KEY")
    studio = Studio(database, tmp_path, eleven)
    (data_dir / "policy").mkdir()
    (data_dir / "policy" / "content.md").write_text("A rule.", encoding="utf-8")
    return studio


def on(studio: Studio, event: str, action: Any) -> None:
    def hook(happened: str, episode: str) -> None:
        if happened == event:
            studio.world.hook = lambda event, episode: None
            action()

    studio.world.hook = hook


def list_voices(data_dir: Path, voices: object) -> None:
    (data_dir / "voices.json").write_text(json.dumps(voices), encoding="utf-8")


# Voices


@pytest.mark.parametrize(
    ("voices", "named"),
    [
        (None, "voices.json is missing"),
        ([], "voices.json"),
        ({"a": {"id": "not an id!"}}, "voices.json"),
        ({"a": {"id": "x", "description": 4}}, "voices.json"),
        ({" a ": {"id": "x"}}, "voices.json"),
    ],
)
def test_an_unusable_voice_list_runs_no_director(
    studio: Studio, voices: object, named: str
) -> None:
    if voices is None:
        (studio.data_dir / "voices.json").unlink()
    else:
        list_voices(studio.data_dir, voices)

    studio.submit()
    studio.run()

    assert named in studio.question()
    assert studio.world.count("vision") == 0


def test_a_name_that_is_listed_twice_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "voices.json"
    path.write_text('{"a": {"id": "x"}, "a": {"id": "y"}}', encoding="utf-8")
    with pytest.raises(StepFailed, match="unique names"):
        read_voice_list(path)


def test_a_vision_with_an_unknown_voice_escalates(studio: Studio) -> None:
    list_voices(studio.data_dir, {"other": {"id": "x"}})

    studio.submit()
    studio.run()

    assert f"no voice named {VOICE_NAME}; it has: other" in studio.question()


@pytest.mark.parametrize(
    "section", ["- Mira: teller", "Narrator: teller", "- Narrator: a\n- Narrator: b"]
)
def test_the_voices_of_a_vision_have_a_format(section: str) -> None:
    text = vision_text().replace(f"- Narrator: {VOICE_NAME}", section)
    with pytest.raises(UnusableVision, match="## Voices"):
        VisionDocument(text, 3, "v6")


class _Free:
    def price(self, paths: EpisodePaths) -> Any:
        raise AssertionError("a refused script is not priced")


@pytest.mark.parametrize(
    ("speaker", "voice_id", "problem"),
    [
        ("Narrator", "second", "must have the voice teller"),
        ("Guard", "stranger", "no speaker of the serial's vision has"),
    ],
)
def test_a_script_uses_only_the_cast(
    tmp_path: Path, speaker: str, voice_id: str, problem: str
) -> None:
    paths = EpisodePaths(tmp_path, "fox", "ep-01")
    paths.episode.mkdir(parents=True)
    list_voices(tmp_path, {VOICE_NAME: {"id": "first"}, "other": {"id": "second"}})
    paths.bible.write_text(
        f"## Voices\n\n- Narrator: {VOICE_NAME}\n- Mira: other\n", encoding="utf-8"
    )
    paths.script.write_text("script", encoding="utf-8")
    row = {"type": "VO", "speaker": speaker, "text": "Hello."}
    paths.lines.write_text(
        json.dumps({"voices": {speaker: voice_id}, "rows": [row]}), encoding="utf-8"
    )

    found = ScriptChecks(_Free(), SerialCasting(tmp_path)).problem(paths)  # type: ignore[arg-type]

    assert found is not None and problem in found


def test_a_voice_removed_after_the_script_sends_nothing(studio: Studio) -> None:
    on(
        studio,
        "end:review_script",
        lambda: list_voices(studio.data_dir, {"other": {"id": "x"}}),
    )

    studio.produce()

    assert f"no voice named {VOICE_NAME}" in studio.question()
    assert studio.eleven.speech == []


# Retakes


def test_a_retake_buys_only_the_changed_row(studio: Studio) -> None:
    studio.world.answers["judge_take"] = ["flat", "still flat"]

    studio.produce()

    assert studio.eleven.speech == [*FIRST_TAKE, "[again] Hello there."]
    assert "The second take is still not good: still flat" in studio.question()


def proposing(studio: Studio, *proposals: Mapping[int, str]) -> None:
    studio.world.answers["judge_take"] = ["flat"]
    studio.world.answers["revise_lines"] = list(proposals)


@pytest.mark.parametrize(
    "text",
    [
        "Hello their.",
        "Hello there you.",
        "Hello.",
        "there Hello.",
        "hello there.",
    ],
)
def test_a_proposal_that_changes_words_is_refused(studio: Studio, text: str) -> None:
    proposing(studio, {0: text})

    studio.produce()

    assert "the approved words changed" in studio.question()
    assert studio.spoken() == FIRST_TAKE
    assert studio.eleven.speech == FIRST_TAKE


@pytest.mark.parametrize(
    "text", ["Were 1.5 miles on.", "We're 15 miles on.", "We're 1 .5 miles on."]
)
def test_punctuation_inside_a_word_is_part_of_it(studio: Studio, text: str) -> None:
    proposing(studio, {1: text})

    studio.produce()

    assert "the approved words changed" in studio.question()
    assert studio.eleven.speech == FIRST_TAKE


def test_tags_and_punctuation_may_change(studio: Studio) -> None:
    changed = "[sighs] Hello... there!"
    proposing(studio, {0: changed})

    studio.produce()

    assert studio.spoken() == [changed, FIRST_TAKE[1]]
    assert studio.eleven.speech == [*FIRST_TAKE, changed]


@pytest.mark.parametrize(
    ("before", "after"),
    [("50% off", "50 off"), ("rock & roll", "rock roll"), ("number #1", "number 1")],
)
def test_a_sign_that_is_read_aloud_is_a_word(before: str, after: str) -> None:
    assert words(before) != words(after)


def test_words_without_tags_and_punctuation() -> None:
    assert words("[low voice] “We’re” — 1.5, (ok)?") == ["We’re", "1.5", "ok"]


@pytest.mark.parametrize(
    "change",
    [
        lambda rows: rows[:-1],
        lambda rows: [*rows, rows[0]],
        lambda rows: rows[::-1],
        lambda rows: [{**rows[0], "speaker": "Mira"}, rows[1]],
        lambda rows: [{**rows[0], "voice": "other"}, rows[1]],
        lambda rows: [rows[0], {**rows[1], "text": "a bang"}],
        lambda rows: [{**rows[0], "type": "LINE"}, rows[1]],
    ],
)
def test_only_the_delivery_may_change(change: Any) -> None:
    approved = [
        {"type": "VO", "text": "Hi.", "speaker": "Narrator", "voice": "a"},
        {"type": "SFX", "text": "bang", "speaker": "", "voice": ""},
    ]

    def rows(items: list[dict[str, str]]) -> list[Row]:
        return [
            Row(line, each["type"], each["text"], each["speaker"], each["voice"])
            for line, each in enumerate(items)
        ]

    assert change_problem(rows(approved), rows(approved)) is None
    assert change_problem(rows(approved), rows(change(approved))) is not None


def test_a_retake_that_changes_nothing_buys_nothing(studio: Studio) -> None:
    proposing(studio, {}, {0: FIRST_TAKE[0]})

    studio.produce()

    assert "the retake changed nothing" in studio.question()
    assert studio.eleven.speech == FIRST_TAKE
    assert studio.world.count("judge_take") == 1


def test_one_more_take_follows_the_owners_instructions(studio: Studio) -> None:
    studio.world.answers["judge_take"] = ["flat", "flat"]
    studio.produce()
    calls = len(studio.world.log.read())

    studio.answer("request_changes", "much slower", about="")
    studio.run()

    first = studio.world.log.read()[calls]
    assert (first["call"], first["feedback"]) == ("revise_lines", "much slower")
    assert studio.eleven.speech[-1] == "[again] [again] Hello there."
    assert len(studio.eleven.speech) == 4


@pytest.mark.parametrize("died_at", ["before buying", "after one row"])
def test_a_crash_after_the_proposal_asks_no_new_one(
    studio: Studio, monkeypatch: pytest.MonkeyPatch, died_at: str
) -> None:
    changed = {0: "[sighs] Hello there.", 1: "[sighs] We're 1.5 miles on."}
    proposing(studio, changed)
    real = voice.buy_take

    def buy(serial: str, episode: str, rebuy: Any) -> None:
        if studio.world.count("revise_lines"):
            monkeypatch.setattr(voice_service, "buy_take", real)
            if died_at == "before buying":
                raise Died
            real(serial, episode, rebuy)
            raise Died
        real(serial, episode, rebuy)

    monkeypatch.setattr(voice_service, "buy_take", buy)
    with pytest.raises(Died):
        studio.produce()
    studio.run()

    assert studio.world.count("revise_lines") == 1
    assert studio.eleven.speech == [*FIRST_TAKE, *changed.values()]


@pytest.mark.parametrize(
    ("setting", "value", "reason"),
    [
        ("VOICE_MAX_CREDITS_PER_TAKE", "5", "VOICE_MAX_CREDITS_PER_TAKE (5)"),
        ("ELEVENLABS_MONTHLY_CREDITS", "5", "left this month"),
        ("VOICE_MAX_CREDITS_PER_TAKE", "many", "must be a non-negative integer"),
    ],
)
def test_a_take_that_does_not_fit_sends_nothing(
    studio: Studio,
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    value: str,
    reason: str,
) -> None:
    on(studio, "end:review_script", lambda: monkeypatch.setenv(setting, value))

    studio.produce()

    assert reason in studio.question()
    assert studio.eleven.speech == []


def test_an_unknown_voice_request_needs_a_new_approval_each_time(
    studio: Studio,
) -> None:
    studio.eleven.speech_replies = [
        Reply(error=TimeoutError()),
        Reply(error=TimeoutError()),
    ]
    studio.produce()
    first = studio.question()
    assert "may or may not have been paid for" in first
    studio.run()
    assert len(studio.eleven.speech) == 1

    studio.answer()
    studio.run()
    assert len(studio.eleven.speech) == 2
    assert "may or may not have been paid for" in studio.question()
    assert studio.question() != first

    studio.answer()
    studio.run()
    assert studio.eleven.speech == [FIRST_TAKE[0]] * 3 + [FIRST_TAKE[1]]
    assert studio.questions() == []


# Sounds


class FromEverySource(Roles):
    """One cue for each source."""

    rows: ClassVar[list[dict[str, str]]] = [
        ROWS[0],
        *({"type": "SFX", "text": t} for t in ("a", "b", "c", "d")),
    ]

    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]:
        made = brief.paths.episode / "made.wav"
        made.write_bytes(wav(0.2))
        return (
            LibraryCue(1, "wind.wav"),
            MadeCue(2, "made.wav"),
            FindCue(3, "door", "a door", 2),
            FindCue(4, "owl", "an owl", 2),
        )


def test_a_run_fills_a_cue_from_each_source(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = Sounds(results={"door": [found()]})
    monkeypatch.setattr(freesound, "HTTPSConnection", web)
    monkeypatch.setenv("FREESOUND_API_KEY", FREESOUND_KEY)
    (studio.data_dir / "sfx").mkdir()
    (studio.data_dir / "sfx" / "wind.wav").write_bytes(wav())
    studio.roles = FromEverySource(studio.world)

    studio.produce()

    listed = json.loads(studio.paths.sfx_cues.read_bytes())
    assert [each["source"] for each in listed] == [
        "library",
        "code",
        "freesound",
        "elevenlabs",
    ]
    for each in listed:
        assert (studio.paths.episode / each["file"]).is_file()
    assert studio.questions() == []


@pytest.fixture
def with_sound(studio: Studio) -> Studio:
    studio.roles.rows = [ROWS[0], {"type": "SFX", "text": "bang"}]  # type: ignore[attr-defined]
    studio.eleven.sound_replies = [Reply(error=TimeoutError())]
    return studio


def test_an_unknown_sound_asks_and_uses_no_fix_round(with_sound: Studio) -> None:
    studio = with_sound
    studio.produce()

    assert "A sound request may or may not" in studio.question()
    assert (studio.world.count("animate"), len(studio.eleven.sounds)) == (1, 1)
    studio.run()
    assert len(studio.eleven.sounds) == 1

    studio.answer()
    studio.run()

    assert len(studio.eleven.sounds) == 2
    assert studio.world.count("animate") == 1
    assert studio.questions() == []
    assert studio.paths.sfx_cues.is_file()


def test_a_failed_animation_is_asked_about_before_the_sound(
    with_sound: Studio,
) -> None:
    studio = with_sound
    studio.world.answers["animate"] = [StepFailed("no kit")]
    studio.produce()
    assert "The step failed: no kit" in studio.question()

    studio.answer()
    studio.run()
    assert "A sound request may or may not" in studio.question()
    assert len(studio.eleven.sounds) == 1

    studio.answer()
    studio.run()
    assert len(studio.eleven.sounds) == 2
    assert studio.world.count("animate") == 2
    assert studio.questions() == []


def test_the_purchase_is_asked_before_the_animation_is_fixed(
    with_sound: Studio,
) -> None:
    studio = with_sound
    studio.world.answers["silent_check"] = [False, False, False]
    studio.produce()
    assert "A sound request may or may not" in studio.question()
    assert studio.world.count("animate") == 1

    studio.answer()
    studio.run()

    assert len(studio.eleven.sounds) == 2
    # Both fix rounds were still there: the purchase used none.
    assert studio.world.count("animate") == 3
    assert "All 2 fix rounds are used up" in studio.question()


def test_changes_to_a_purchase_do_not_repeat_it(with_sound: Studio) -> None:
    studio = with_sound
    studio.produce()

    studio.answer("request_changes", "quieter")
    studio.run()

    assert len(studio.eleven.sounds) == 1
    assert "A sound request may or may not" in studio.question()


class PromptsFollowFeedback(Roles):
    """Two bought sounds, whose prompts take up whatever the feedback says."""

    rows: ClassVar[list[dict[str, str]]] = [
        ROWS[0],
        {"type": "SFX", "text": "bang"},
        {"type": "SFX", "text": "crash"},
    ]

    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]:
        return tuple(
            FindCue(line, row["text"], f"{row['text']} {brief.feedback}".strip(), 2)
            for line, row in enumerate(self.rows)
            if row["type"] == "SFX"
        )


def test_an_approval_sends_only_that_sound_after_other_instructions(
    studio: Studio,
) -> None:
    studio.roles = PromptsFollowFeedback(studio.world)
    studio.eleven.sound_replies = [Reply(), Reply(error=TimeoutError())]
    studio.world.answers["animate"] = [StepFailed("no kit")]
    studio.produce()

    studio.answer("request_changes", "brighter colours")
    studio.run()
    assert "A sound request may or may not" in studio.question()
    studio.answer()
    studio.run()

    sent = [each["text"] for each in studio.eleven.sounds]
    assert sent == ["bang", "crash", "crash"]
    assert studio.questions() == []


def test_a_missing_sound_setting_is_named(
    studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SFX_MAX_CREDITS_PER_EPISODE")
    studio.roles.rows = [ROWS[0], {"type": "SFX", "text": "bang"}]  # type: ignore[attr-defined]
    studio.produce()
    assert "SFX_MAX_CREDITS_PER_EPISODE" in studio.question()
    assert studio.eleven.sounds == []
