"""`content-factory measure-episode` from idea to report, with fakes."""

import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from production_fakes import IDEA, LINES, SOUNDS, SPOKEN, Run, World, make_world
from test_voice import Answer

from content_factory import cli, measure_episode, process_tree
from content_factory.agent_run import (
    InvalidResult,
    NotSignedIn,
    OtherError,
    PlanLimit,
    Timeout,
)
from content_factory.ledger import Ledger
from content_factory.production.episode import serial_slug


@pytest.fixture
def world(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> World:
    # A test that needs the kit to be missing has it written under another name:
    # Windows may refuse to rename a folder that was just written.
    marker = request.node.get_closest_marker("kit_folder")
    return make_world(tmp_path, monkeypatch, *(marker.args if marker else ()))


@pytest.fixture
def run(world: World, monkeypatch: pytest.MonkeyPatch) -> Run:
    """An invocation; renders are events too."""
    real = process_tree.run

    def render(command: Any, **arguments: Any) -> int | None:
        code = real(command, **arguments)
        world.event("render")
        return code

    monkeypatch.setattr(process_tree, "run", render)
    return Run(world, monkeypatch)


HAPPY = [
    "vision",
    "script",
    "script_review",
    "question",
    "voice_outputs",
    "sfx",
    "animation",
    "post",
    "render",
    "check",
    "final",
]


def test_a_full_run_is_approved(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run() == 0

    assert world.events == HAPPY
    for name in ("script.md", "lines.json", "post.md"):
        assert (world.episode / name).is_file()
    assert (world.serial / "vision.md").is_file()
    assert (world.episode / "public" / "voice.mp3").is_file()
    assert (world.episode / "out" / "episode.mp4").read_bytes() == b"video"
    assert [path.name for path in (world.episode / "out").glob("*.mp4")] == [
        "episode.mp4"
    ]
    assert world.elevenlabs.texts == SPOKEN
    report = world.report()
    assert report["outcome"] == "approved"
    assert report["renders"]["count"] == 1
    assert report["elevenlabs"] == {
        "credits": sum(map(len, SPOKEN)),
        "estimated_credits": sum(map(len, SPOKEN)),
    }
    assert report["disk"]["video_bytes"] == 5
    assert report["disk"]["serial_bytes"] > 5
    assert report["checks"][0]["id"] == "loudness"
    out = capsys.readouterr().out
    assert str(world.episode / "run" / "report.txt") in out
    assert "Outcome: approved" in (world.episode / "run" / "report.txt").read_text()


def test_the_question_shows_the_cost_and_the_files_first(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    run(answer="no\n")

    shown = capsys.readouterr().out.split("Type yes")[0]
    assert f"about {sum(map(len, SPOKEN))} credits" in shown
    assert "VOICE_MAX_CREDITS_PER_TAKE: 500" in shown
    assert "ELEVENLABS_MONTHLY_CREDITS: 1000" in shown
    for path in (
        world.serial / "vision.md",
        world.episode / "script.md",
        world.episode / "lines.json",
    ):
        assert str(path) in shown


def test_a_finished_run_does_nothing_more(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run() == 0
    events, sent = list(world.events), list(world.elevenlabs.texts)
    capsys.readouterr()

    assert run() == 0

    assert (world.events, world.elevenlabs.texts) == (events, sent)
    out = capsys.readouterr().out
    assert "Approved" in out and "report.txt" in out


def test_a_rerun_of_a_finished_run_replaces_a_stale_report(
    world: World, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.broken["sfx"] = Timeout("too slow")
    assert run() == 1

    def locked_by_another_program(*_: object) -> Path:
        raise PermissionError(13, "Access is denied", "report.txt")

    with monkeypatch.context() as patch:
        patch.setattr(measure_episode, "write_report", locked_by_another_program)
        assert run() == 1
    assert world.report()["outcome"] == "failed"

    assert run() == 0

    assert world.report()["outcome"] == "approved"
    text = (world.episode / "run" / "report.txt").read_text()
    assert "Outcome: approved" in text


# One script revision and one fix round, so that every kind of step repeats.
ROUNDS = [
    *["vision", "script", "script_review", "script", "script_review"],
    *["question", "voice_outputs", "sfx"],
    *["animation", "post", "render", "check", "final"],
    *["animation", "post", "render", "check", "final"],
]


@pytest.mark.parametrize(
    "position",
    range(len(ROUNDS)),
    ids=[f"{n}-{event}" for n, event in enumerate(ROUNDS)],
)
def test_an_interrupted_run_continues_where_it_stopped(
    world: World, run: Run, position: int
) -> None:
    world.reviews = ["revise"]
    world.finals = ["fix"]
    event = ROUNDS[position]
    world.interrupt_at = (event, ROUNDS[: position + 1].count(event))

    with pytest.raises(KeyboardInterrupt):
        run()
    assert run() == 0

    # Only the interrupted step is done a second time.
    assert world.events == ROUNDS[: position + 1] + ROUNDS[position:]
    assert world.elevenlabs.texts == SPOKEN
    assert list((world.episode / "out").glob("*.mp4")) == [
        world.episode / "out" / "episode.mp4"
    ]


def test_a_take_interrupted_between_rows_asks_for_the_rest(
    world: World,
    run: Run,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    start = Ledger.start
    calls: list[str] = []

    def stop_before_second(ledger: Ledger, key: str, estimate: int) -> str:
        calls.append(key)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return start(ledger, key, estimate)

    monkeypatch.setattr(Ledger, "start", stop_before_second)
    with pytest.raises(KeyboardInterrupt):
        run()
    capsys.readouterr()

    assert run() == 0

    assert f"about {len(SPOKEN[1])} credits for 1 rows" in capsys.readouterr().out
    assert world.events.count("question") == 2
    assert world.elevenlabs.texts == SPOKEN


def test_an_unresolved_row_needs_the_voice_command(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    # Interrupted after connecting: the request may have been paid for.
    world.elevenlabs.answers = [Answer(send_error=KeyboardInterrupt())]  # type: ignore[arg-type]
    with pytest.raises(KeyboardInterrupt):
        run()
    sent = len(world.elevenlabs.texts)
    capsys.readouterr()

    assert run() == 1

    assert len(world.elevenlabs.texts) == sent
    assert world.events.count("question") == 1
    slug = serial_slug(IDEA)
    output = capsys.readouterr().out
    assert f"content-factory voice {slug} ep-01 --resend" in output
    assert "may charge again" in output

    assert cli.main(["voice", slug, "ep-01", "--resend"]) == 0
    sent = len(world.elevenlabs.texts)
    assert run() == 0
    assert len(world.elevenlabs.texts) == sent
    assert world.events.count("question") == 1
    report = world.report()["elevenlabs"]
    # The interrupted request and the resend are both counted.
    assert report["credits"] == sum(map(len, SPOKEN)) + len(SPOKEN[0])


@pytest.mark.parametrize("answer", ["no\n", "\n", "", "YES please\n"])
def test_only_yes_buys(world: World, run: Run, answer: str) -> None:
    assert run(answer=answer) == 1

    assert world.elevenlabs.connections == 0
    assert world.report()["outcome"] == "declined"

    assert run(answer=answer) == 1
    assert world.events == ["vision", "script", "script_review", "question", "question"]


def test_closed_input_buys_nothing(
    world: World, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = open(__file__)  # noqa: SIM115
    closed.close()
    monkeypatch.setattr(sys, "stdin", closed)

    assert cli.main(["measure-episode", IDEA]) == 1
    assert world.elevenlabs.connections == 0


@pytest.mark.parametrize(("answer", "code"), [("", 1), ("no\n", 1), ("yes\n", 0)])
def test_only_what_is_typed_after_the_question_counts(
    world: World, run: Run, answer: str, code: int
) -> None:
    world.typed_ahead = "yes\n"

    assert run(answer=answer) == code

    assert world.elevenlabs.texts == (SPOKEN if code == 0 else [])


def test_nothing_is_bought_without_a_terminal(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    world.interactive = False

    assert run() == 1

    assert world.elevenlabs.connections == 0
    out = capsys.readouterr().out
    assert "Nothing was bought: standard input is not an interactive terminal" in out
    assert "Type yes" not in out
    assert world.report()["outcome"] == "declined"

    world.interactive = True
    assert run() == 0
    assert world.events.count("script") == 1
    assert world.elevenlabs.texts == SPOKEN


def test_saved_rows_need_no_terminal(world: World, run: Run) -> None:
    world.interrupt_at = ("voice_outputs", 1)
    with pytest.raises(KeyboardInterrupt):
        run()
    world.interactive = False

    assert run() == 0


def test_a_change_while_asking_buys_nothing(
    world: World,
    run: Run,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def change_then_agree(*_: object) -> bool:
        lines = json.loads(json.dumps(LINES))
        lines["rows"][1]["text"] = "Something else entirely."
        (world.episode / "lines.json").write_text(json.dumps(lines))
        return True

    monkeypatch.setattr(
        "content_factory.production.console.Console.confirm", change_then_agree
    )

    assert run() == 1

    assert world.elevenlabs.connections == 0
    assert "nothing was bought" in capsys.readouterr().out


def test_three_rejected_scripts_stop_the_run(world: World, run: Run) -> None:
    world.reviews = ["revise"] * 3

    assert run() == 1

    assert world.events == ["vision", *["script", "script_review"] * 3]
    assert world.elevenlabs.connections == 0
    report = world.report()
    assert report["outcome"] == "stopped"
    assert report["script_rounds"] == 3
    assert "review says revise" in report["reason"]
    assert "review says revise" in world.tasks[-2]  # the writer got the feedback


@pytest.mark.parametrize(
    ("lines", "reason"),
    [
        ({"voices": {}, "rows": []}, "no VO or LINE row"),
        (
            {
                "voices": {"N": "v"},
                "rows": [{"type": "VO", "speaker": "N", "text": "a" * 501}],
            },
            "more than the limit of 500",
        ),
    ],
    ids=["invalid", "too expensive"],
)
def test_bad_lines_use_a_round_without_the_director(
    world: World, run: Run, lines: dict[str, Any], reason: str
) -> None:
    world.lines = lines

    assert run() == 1

    assert world.events == ["vision", "script", "script", "script"]
    assert reason in world.report()["reason"]


@pytest.mark.parametrize("cause", ["render", "checks", "director"])
def test_two_fix_rounds_then_stop(world: World, run: Run, cause: str) -> None:
    if cause == "render":
        (world.design / "mode").write_text("fail")
    world.checks = [False] * 3 if cause == "checks" else []
    world.finals = ["fix"] * 3 if cause == "director" else []

    assert run() == 1

    assert len(run.renders()) == 3
    assert world.events.count("animation") == 3
    assert world.events.count("final") == (3 if cause == "director" else 0)
    report = world.report()
    assert (report["outcome"], report["fix_rounds"]) == ("stopped", 2)
    expected = {
        "render": "the kit broke",
        "checks": "Too quiet.",
        "director": "director says fix",
    }
    assert expected[cause] in report["reason"]
    assert expected[cause] in world.tasks[-2 if cause != "director" else -3]


def test_the_three_causes_share_the_limit(world: World, run: Run) -> None:
    mode = world.design / "mode"
    mode.write_text("fail")
    world.checks = [False]
    world.finals = ["fix"]
    animate = world._animation

    def repair_render() -> dict[str, str]:
        if world.events.count("animation") > 1:
            mode.write_text("good")
        return animate()

    world._animation = repair_render  # type: ignore[method-assign]

    assert run() == 1

    assert len(run.renders()) == 3
    assert world.report()["fix_rounds"] == 2
    assert world.report()["renders"]["failed"] == 1
    assert world.events.count("final") == 1


@pytest.mark.parametrize("where", ["vision", "final"])
def test_a_director_stop_is_final(world: World, run: Run, where: str) -> None:
    (world.visions if where == "vision" else world.finals).append("stop")

    assert run() == 1
    before = list(world.events), list(world.elevenlabs.texts), run.renders()
    assert world.report()["outcome"] == "stopped"

    assert run() == 1
    assert (world.events, world.elevenlabs.texts, run.renders()) == before


AGENT_STEPS = [
    "vision",
    "script",
    "script_review",
    "sfx",
    "animation",
    "post",
    "final",
]


@pytest.mark.parametrize("step", AGENT_STEPS)
def test_a_plan_limit_pauses_the_run(
    world: World, run: Run, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    resets = datetime(2026, 12, 29, 10, 30, tzinfo=UTC)
    world.broken[step] = PlanLimit("limit", resets, None)

    assert run() == 1

    out = capsys.readouterr().out
    assert "Paused at" in out
    assert f"{resets.astimezone():%Y-%m-%d %H:%M}" in out
    assert "Run the same command again" in out
    paused = world.state()
    assert (paused["script_rounds"] <= 1, paused["fix_rounds"]) == (True, 0)

    assert run() == 0

    assert world.events.count(step) == 2
    report = world.report()
    assert (report["script_rounds"], report["fix_rounds"]) == (1, 0)
    (wait,) = report["waits"]
    assert wait["resets_at"] == resets.isoformat()
    assert wait["started_at"] <= wait["resumed_at"]


@pytest.mark.parametrize(
    "outcome",
    [
        Timeout("too slow"),
        InvalidResult("bad result"),
        NotSignedIn("sign in"),
        OtherError("broke"),
    ],
    ids=lambda outcome: outcome.outcome,
)
def test_an_agent_failure_repeats_only_that_step(
    world: World, run: Run, outcome: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    world.broken["sfx"] = outcome

    assert run() == 1
    assert f"Failed at sfx: sound-producer: {outcome.outcome}: {outcome.message}" in (
        capsys.readouterr().out
    )

    assert run() == 0
    assert world.events == [*HAPPY[:6], "sfx", *HAPPY[6:]]


@pytest.mark.parametrize(
    ("name", "step"), [("vision.md", "vision"), ("post.md", "post")]
)
def test_a_missing_file_repeats_only_that_step(
    world: World, run: Run, name: str, step: str
) -> None:
    world.skipped.add(name)

    assert run() == 1
    assert name in world.report()["reason"]

    world.skipped.clear()
    assert run() == 0
    assert world.events.count(step) == 2
    assert world.events.count("script") == 1


def _sound(**changes: Any) -> list[dict[str, Any]]:
    return [SOUNDS[0], SOUNDS[1] | changes]


@pytest.mark.parametrize(
    ("sounds", "reason"),
    [
        (SOUNDS[:1], "no sound for rows[2]"),
        (_sound(source="elevenlabs"), "source 'elevenlabs'"),
        (_sound(file="public/sfx/none.wav"), "none.wav"),
        (_sound(file="../../vision.md"), "vision.md"),
        (_sound(file=str(Path(__file__))), "not a sound file"),
        (_sound(file="public/\0.wav"), "not a sound file"),
    ],
    ids=["uncovered", "source", "missing", "outside", "absolute", "null byte"],
)
def test_incomplete_sounds_are_refused(
    world: World, run: Run, sounds: list[dict[str, Any]], reason: str
) -> None:
    world.sounds = sounds

    assert run() == 1

    assert reason in world.report()["reason"]
    assert world.events[-1] == "sfx"

    world.sounds = SOUNDS
    assert run() == 0


@pytest.mark.parametrize(
    "missing",
    [
        "ELEVENLABS_API_KEY",
        "ELEVENLABS_MONTHLY_CREDITS",
        "VOICE_MAX_CREDITS_PER_TAKE",
        "designs/v6/DESIGN.md",
        pytest.param("designs/v6/kit", marks=pytest.mark.kit_folder("elsewhere")),
        "designs/v6/render.json",
        "policy/content.md",
        "ffmpeg",
    ],
)
def test_nothing_starts_while_something_is_missing(
    world: World,
    run: Run,
    missing: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if missing == "ffmpeg":
        monkeypatch.setenv("PATH", "")
    elif missing.isupper():
        monkeypatch.delenv(missing)
    elif missing != "designs/v6/kit":
        (world.data_dir / missing).unlink()

    assert not (world.data_dir / missing).exists()
    assert run() == 1

    error = capsys.readouterr().err.replace("\\", "/")
    assert error.startswith("error: ") and missing in error
    assert world.events == []
    assert not world.serial.exists()


def test_without_data_dir(
    world: World,
    run: Run,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("DATA_DIR")
    assert run() == 1
    assert "DATA_DIR" in capsys.readouterr().err


@pytest.mark.parametrize(
    "content", ["", "[]", '{"command": []}', '{"command": "a b"}', '{"command": [1]}']
)
def test_an_invalid_render_json_is_refused(
    world: World, run: Run, content: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (world.design / "render.json").write_text(content)
    assert run() == 1
    assert "render.json" in capsys.readouterr().err
    assert world.events == []


def test_a_serial_folder_without_state_is_left_alone(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    world.serial.mkdir()
    (world.serial / "vision.md").write_text("mine")

    assert run() == 1

    assert "no run state" in capsys.readouterr().err
    assert world.events == []
    assert [path.name for path in world.serial.rglob("*")] == ["vision.md"]


HOLD = """
import os, sys, time
from pathlib import Path
from content_factory.production.episode import EpisodePaths
from content_factory.production.run_store import run_lock

with run_lock(EpisodePaths(Path(sys.argv[1]), sys.argv[2], "ep-01")):
    print(os.getpid(), flush=True)
    time.sleep(60)
"""


def test_a_second_process_is_refused_until_the_first_is_gone(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    command = [sys.executable, "-c", HOLD, str(world.data_dir), serial_slug(IDEA)]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as holder:
        try:
            assert holder.stdout is not None
            pid = int(holder.stdout.readline())
            assert run() == 1
            assert "another process" in capsys.readouterr().err
            assert world.events == []
        finally:
            # Not holder.kill(): on Windows that stops only the venv's launcher.
            os.kill(pid, signal.SIGTERM)

    assert run() == 0


def test_the_report_adds_up_every_invocation(world: World, run: Run) -> None:
    records = world.data_dir / "agent-runs.jsonl"
    other = {"role": "director", "model": "opus", "duration_seconds": 100.0}
    records.write_text(
        json.dumps(other) + "\n" + json.dumps(other | {"run": "another"}) + "\n"
    )
    (world.design / "mode").write_text("fail")
    world.broken["sfx"] = Timeout("too slow")
    assert run() == 1
    run_id = world.state()["run_id"]
    extra = {
        "run": run_id,
        "role": "animator",
        "model": "opus",
        "duration_seconds": 2.0,
        "usage": None,
        "model_usage": None,
    }
    two = extra | {
        "role": "post-producer",
        "model": "sonnet",
        "model_usage": {"fake-small": {"inputTokens": 1}, "fake-tiny": {}},
    }
    with records.open("a") as file:
        file.write(json.dumps(extra) + "\n" + json.dumps(two) + "\n")

    assert run() == 1

    report = world.report()
    agents = {row["role"]: row for row in report["agents"]}
    assert agents["director"]["attempts"] == 2
    assert agents["director"]["duration_seconds"] == 3.0
    assert agents["sound-producer"]["attempts"] == 2
    assert agents["animator"]["attempts_without_usage"] == 1
    assert report["attempts_without_usage"] == 1
    tokens = {(row["role"], row["model"]): row for row in report["tokens"]}
    assert tokens[("director", "fake-large")] == {
        "role": "director",
        "model": "fake-large",
        "input": 20,
        "output": 40,
        "cache_read": 60,
        "cache_write": 80,
    }
    assert tokens[("post-producer", "fake-small")]["input"] == 1
    assert ("post-producer", "fake-tiny") in tokens
    assert report["renders"]["count"] == report["renders"]["failed"] == 3
    assert report["renders"]["seconds"] > 0
    assert report["elevenlabs"]["credits"] == sum(map(len, SPOKEN))


def test_a_reported_cost_is_not_an_estimate(world: World, run: Run) -> None:
    world.elevenlabs.answers = [Answer(cost="7")]

    assert run() == 0

    assert world.report()["elevenlabs"] == {
        "credits": 7 + len(SPOKEN[1]),
        "estimated_credits": len(SPOKEN[1]),
    }


def test_rows_bought_before_the_run_are_not_counted(world: World, run: Run) -> None:
    episode = world.data_dir / "serials" / "older" / "episodes" / "ep-01"
    episode.mkdir(parents=True)
    (episode / "lines.json").write_text(json.dumps(LINES))
    assert cli.main(["voice", "older", "ep-01"]) == 0

    assert run() == 0

    assert world.events.count("question") == 0
    assert world.report()["elevenlabs"]["credits"] == 0


def test_an_interrupted_render_leaves_no_partial_file(world: World, run: Run) -> None:
    world.interrupt_at = ("render", 1)

    with pytest.raises(KeyboardInterrupt):
        run()

    assert list((world.episode / "out").glob("*")) == []
    assert run() == 0
    assert len(set(run.renders())) == 2  # each with a new name
    assert world.report()["renders"]["count"] == 2


def test_help_shows_the_one_argument(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["measure-episode", "--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert "usage: content-factory measure-episode [-h] idea" in out


def test_a_blank_idea_is_refused() -> None:
    with pytest.raises(SystemExit):
        cli.main(["measure-episode", "  "])


def test_the_same_idea_finds_the_same_serial() -> None:
    slug = serial_slug("  The   last\tbus, ever!\n")
    assert slug == serial_slug("The last bus, ever!")
    assert slug.startswith("the-last-bus-ever-")
    assert slug != serial_slug("The last bus")
    assert serial_slug("мост " * 40).startswith("idea-")


def test_a_render_program_that_cannot_start_uses_no_round(
    world: World, run: Run
) -> None:
    command = world.design / "render.json"
    good = command.read_text()
    command.write_text('{"command": ["no-such-program-anywhere"]}')

    assert run() == 1

    report = world.report()
    assert "no-such-program-anywhere" in report["reason"]
    assert (report["renders"]["count"], report["fix_rounds"]) == (0, 0)
    command.write_text(good)
    assert run() == 0
    assert world.events.count("animation") == 1


def test_what_a_killed_render_left_is_removed(world: World, run: Run) -> None:
    world.interrupt_at = ("post", 1)
    with pytest.raises(KeyboardInterrupt):
        run()
    # As a process that was killed while rendering would leave it.
    state = world.state() | {"stage": "render", "rendering": "render-killed"}
    (world.episode / "run" / "state.json").write_text(json.dumps(state))
    partial = world.episode / "out" / "render-killed.mp4"
    partial.parent.mkdir(exist_ok=True)
    partial.write_bytes(b"partial")
    (world.episode / "post.md").write_text("post")

    assert run() == 0

    assert not partial.exists()
    renders = world.report()["renders"]
    assert (renders["count"], renders["failed"]) == (2, 1)
