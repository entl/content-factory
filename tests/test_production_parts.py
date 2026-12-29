"""The render command, the environment filter and the role files."""

import json
import sys
from pathlib import Path

import pytest

from content_factory.environment import filtered_environment
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import RenderNotStarted
from content_factory.production.render_command import CommandRenderer, RenderMode
from content_factory.production.roles import ROLES, Role


@pytest.fixture
def paths(tmp_path: Path) -> EpisodePaths:
    paths = EpisodePaths(tmp_path / "data folder", "a-serial", "ep-01")
    paths.episode.mkdir(parents=True)
    return paths


SCRIPT = """
import json, os, sys, time
from pathlib import Path
design, episode, name, mode = sys.argv[1:5]
(Path(episode) / "seen.json").write_text(
    json.dumps({"arguments": sys.argv[1:4], "secret": os.environ.get("MY_PAT")})
)
(Path(episode) / "out" / f"{name}.mp4").write_bytes(b"partial")
print("x" * 5000)
print("the last words", flush=True)
if mode == "hang":
    time.sleep(60)
sys.exit(2 if mode == "fail" else 0)
"""


def design(paths: EpisodePaths, mode: str) -> Design:
    folder = paths.data_dir / "my design"
    folder.mkdir()
    (folder / "render.py").write_text(SCRIPT)
    command = [sys.executable, "{design}/render.py", "{design}", "{episode}"]
    return Design(folder, (*command, "{name}", mode))


def videos(paths: EpisodePaths) -> list[str]:
    return [path.name for path in (paths.episode / "out").glob("*.mp4")]


def test_a_render_fills_the_placeholders_and_hides_secrets(
    paths: EpisodePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MY_PAT", "secret")
    the_design = design(paths, "good")

    result = CommandRenderer(RenderMode.FINAL).render(paths, the_design, "one")

    assert result.succeeded
    assert videos(paths) == ["episode.mp4"]
    seen = json.loads((paths.episode / "seen.json").read_text())
    assert seen == {
        "arguments": [str(the_design.folder), str(paths.episode), "one"],
        "secret": None,
    }


@pytest.mark.parametrize(
    ("mode", "limit", "why"),
    [("fail", 60.0, "exited with code 2"), ("hang", 1.0, "longer than 1 seconds")],
)
def test_a_failed_render_leaves_no_file_and_ends_with_its_log(
    paths: EpisodePaths, mode: str, limit: float, why: str
) -> None:
    result = CommandRenderer(RenderMode.FINAL, limit).render(
        paths, design(paths, mode), "one"
    )

    assert not result.succeeded
    assert why in result.feedback
    assert result.feedback.rstrip().endswith("the last words")
    assert len(result.feedback) < 2500
    assert videos(paths) == []
    assert (paths.run / "one.log").is_file()


def test_a_render_that_makes_no_video_fails(paths: EpisodePaths) -> None:
    command = (sys.executable, "-c", "pass")
    result = CommandRenderer(RenderMode.FINAL).render(
        paths, Design(paths.data_dir, command), "one"
    )

    assert not result.succeeded
    assert "did not create out/one.mp4" in result.feedback


def test_a_program_that_does_not_exist(paths: EpisodePaths) -> None:
    the_design = Design(paths.data_dir, ("no-such-program-anywhere",))

    with pytest.raises(RenderNotStarted, match="no-such-program-anywhere"):
        CommandRenderer(RenderMode.FINAL).render(paths, the_design, "one")


@pytest.mark.parametrize(
    "name", ["GITHUB_PAT", "PAT", "MY_PAT_2", "SLACK_WEBHOOK_URL", "webhook"]
)
def test_the_filter_removes(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, "value")
    assert name.upper() not in {each.upper() for each in filtered_environment()}


@pytest.mark.parametrize("name", ["PATH", "PATHEXT", "COMPATIBILITY", "PATTERN"])
def test_the_filter_keeps(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, "value")
    assert filtered_environment()[name] == "value"


@pytest.mark.parametrize("role", ROLES, ids=lambda role: role.name)
def test_role_instructions_are_reusable(role: Role) -> None:
    text = " ".join(role.instructions().split())

    for word in ("measure-episode", "v6", "Milestone", "D:\\", "/home/"):
        assert word not in text
    for needed in ("design", "content policy", "playbook", "interrupted", "run folder"):
        assert needed in text.lower()
