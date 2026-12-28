from pathlib import Path

import pytest
from fakes import Fake, answer, result, run

from content_factory import agent_run
from content_factory.cli import main


@pytest.fixture
def data_dir(tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "data"
    path.mkdir()
    monkeypatch.setenv("DATA_DIR", str(path))
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    return path


def test_help_lists_check_agent(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "check-agent" in capsys.readouterr().out


def test_success(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check-agent"]) == 0
    out = capsys.readouterr().out
    assert '{"reply": "ok"}' in out
    assert str(data_dir / "agent-runs.jsonl") in out
    (printed,) = fake.runs()
    arguments = printed["arguments"]
    assert arguments[arguments.index("--model") + 1] == "haiku"
    # The check reads nothing from the web, so its tools are not limited.
    assert "--tools" not in arguments
    assert not Path(printed["cwd"]).exists()


@pytest.mark.parametrize(
    ("messages", "error"),
    [
        ([], "error: other_error: "),
        (
            [
                {
                    "type": "rate_limit_event",
                    "rate_limit_info": {"status": "rejected", "resetsAt": 1798491600},
                },
                result(is_error=True, result="429"),
            ],
            "error: plan_limit: 429 (resets at 2026-12-28T21:00:00+00:00)",
        ),
        (
            [result(is_error=True, result="You've hit your limit · resets 3pm")],
            "(resets 3pm)",
        ),
    ],
)
def test_failure(
    data_dir: Path,
    fake: Fake,
    capsys: pytest.CaptureFixture[str],
    messages: list[dict[str, object]],
    error: str,
) -> None:
    fake.set(run(*messages, exit=1))
    assert main(["check-agent"]) == 1
    captured = capsys.readouterr()
    assert error in captured.err
    assert captured.out == ""


def test_needs_only_data_dir(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check-agent"]) == 1
    assert "missing settings: DATA_DIR." in capsys.readouterr().err


def test_without_the_data_folder(
    data_dir: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir.rmdir()
    fake.set(answer())
    assert main(["check-agent"]) == 1
    assert "agent-runs.jsonl" in capsys.readouterr().err
    assert fake.calls() == []
