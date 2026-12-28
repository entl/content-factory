import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fakes import (
    MODEL_USAGE,
    SIGNED_IN,
    USAGE,
    Fake,
    answer,
    result,
    run,
)

from content_factory import process_tree
from content_factory.agent_run import (
    InvalidResult,
    NotSignedIn,
    OtherError,
    Outcome,
    PlanLimit,
    Success,
    Timeout,
    run_role,
)
from content_factory.settings import VARIABLES

SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}},
    "required": ["reply"],
}
FIELDS = {
    "run",
    "started_at",
    "role",
    "attempt",
    "model",
    "duration_seconds",
    "usage",
    "model_usage",
    "outcome",
}
# The time limit of a run that hangs, which its test has to sit out. It must
# still leave a busy PC time to start the stand-in and its child, which takes a
# second or two there.
HANG_LIMIT_SECONDS = 3


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    work, data = tmp_path / "work", tmp_path / "data"
    work.mkdir()
    data.mkdir()
    return work, data


@pytest.fixture
def call(fake: Fake, folders: tuple[Path, Path]) -> Any:
    def call(**changes: Any) -> Outcome:
        arguments: dict[str, Any] = {
            "role": "tester",
            "instructions": "Secret instructions, naïve ✓",
            "task": "The task text: Ünïcode 漢字 ✓\nsecond line",
            "working_folder": folders[0],
            "model": "haiku",
            "time_limit": 60,
            "result_schema": SCHEMA,
            "reads_web": False,
            "data_dir": folders[1],
            "program": fake.program,
        }
        return run_role(**(arguments | changes))

    return call


def records(folders: tuple[Path, Path]) -> list[dict[str, Any]]:
    text = (folders[1] / "agent-runs.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def outcomes(folders: tuple[Path, Path]) -> list[str]:
    return [record["outcome"] for record in records(folders)]


if sys.platform == "win32":
    import ctypes

    def alive(pid: int) -> bool:
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        running = kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        kernel32.CloseHandle(handle)
        return bool(running)

else:

    def alive(pid: int) -> bool:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except FileNotFoundError:
            return False
        return stat.rpartition(")")[2].split()[0] != "Z"


def pids(fake: Fake) -> list[int]:
    return [
        int((fake.folder / name).read_text()) for name in ("parent.pid", "child.pid")
    ]


def test_the_record_names_the_run(call: Any, folders: tuple[Path, Path]) -> None:
    call(run="run-7")
    assert [record["run"] for record in records(folders)] == ["run-7"]


def test_success(call: Any, folders: tuple[Path, Path]) -> None:
    assert call() == Success({"reply": "ok"})

    (record,) = records(folders)
    assert record["outcome"] == "success"
    assert record["role"] == "tester"
    assert record["run"] is None
    assert record["model"] == "haiku"
    assert record["attempt"] == 1
    assert record["usage"] == USAGE
    assert record["model_usage"] == MODEL_USAGE
    assert record["duration_seconds"] > 0
    started = datetime.fromisoformat(record["started_at"])
    assert started.utcoffset() == timedelta(0)


MISSING = answer(structured_output=None)
BROKEN = answer(structured_output={"reply": 1})
EXHAUSTED = answer(
    subtype="error_max_structured_output_retries",
    is_error=True,
    structured_output=None,
)


@pytest.mark.parametrize("invalid", [MISSING, BROKEN, EXHAUSTED])
def test_invalid_result_is_retried_once(
    call: Any, fake: Fake, folders: tuple[Path, Path], invalid: dict[str, Any]
) -> None:
    fake.set(invalid, answer())
    assert call() == Success({"reply": "ok"})
    assert len(fake.runs()) == 2
    assert outcomes(folders) == ["invalid_result", "success"]
    assert [record["attempt"] for record in records(folders)] == [1, 2]


@pytest.mark.parametrize("invalid", [MISSING, BROKEN, EXHAUSTED])
def test_two_invalid_results(
    call: Any, fake: Fake, folders: tuple[Path, Path], invalid: dict[str, Any]
) -> None:
    fake.set(invalid)
    outcome = call()
    assert isinstance(outcome, InvalidResult)
    assert outcome.message
    assert len(fake.runs()) == 2
    assert outcomes(folders) == ["invalid_result", "invalid_result"]


def limit(text: str, **fields: Any) -> dict[str, Any]:
    return result(is_error=True, result=text, structured_output=None, **fields)


def event(status: str, **info: Any) -> dict[str, Any]:
    return {"type": "rate_limit_event", "rate_limit_info": {"status": status, **info}}


@pytest.mark.parametrize(
    ("messages", "resets_at", "reset_text"),
    [
        (
            [event("rejected", resetsAt=1798491600), limit("API Error: 429")],
            datetime(2026, 12, 28, 21, 0, tzinfo=UTC),
            None,
        ),
        ([limit("You've hit your session limit · resets 3:45pm")], None, "3:45pm"),
        ([limit("You’ve hit your weekly limit")], None, None),
        ([event("rejected", resetsAt="soon"), limit("429")], None, None),
        ([event("rejected", resetsAt=1798491600000), limit("429")], None, None),
    ],
)
def test_plan_limit(
    call: Any,
    fake: Fake,
    folders: tuple[Path, Path],
    messages: list[dict[str, Any]],
    resets_at: datetime | None,
    reset_text: str | None,
) -> None:
    fake.set(run(*messages, exit=1))
    outcome = call()
    assert isinstance(outcome, PlanLimit)
    assert outcome.resets_at == resets_at
    assert outcome.reset_text == reset_text
    assert outcome.message
    assert len(fake.runs()) == 1
    assert outcomes(folders) == ["plan_limit"]


def test_not_signed_in_before_the_run(
    call: Any, fake: Fake, folders: tuple[Path, Path]
) -> None:
    fake.set(answer(), auth='{"loggedIn": false, "authMethod": "none"}')
    assert isinstance(call(), NotSignedIn)
    assert len(fake.calls()) == 1
    assert fake.runs() == []
    assert outcomes(folders) == ["not_signed_in"]


@pytest.mark.parametrize(
    "fields",
    [
        {"api_error_status": 401, "result": "nope"},
        {"result": "Not logged in · Please run /login"},
        {"result": "Login expired"},
        {"result": "Login reached its time limit"},
        {"result": "Failed to authenticate"},
        {"result": "OAuth token revoked"},
        {"subtype": "error_during_execution", "errors": ["Not logged in"]},
    ],
)
def test_not_signed_in_from_the_run(
    call: Any, fake: Fake, fields: dict[str, Any]
) -> None:
    error = {"is_error": True, "structured_output": None} | fields
    fake.set(run(result(**error), exit=1))
    assert isinstance(call(), NotSignedIn)
    assert len(fake.runs()) == 1


@pytest.mark.parametrize(
    ("auth", "named"),
    [
        *(
            (json.dumps({"authMethod": method, "email": "me@example.com"}), method)
            for method in ("api_key", "api_key_helper", "oauth_token", "third_party")
        ),
        ("not JSON me@example.com", "could not read"),
        ('{"email": "me@example.com"}', "could not read"),
        ("[]", "could not read"),
    ],
)
def test_other_sign_in_is_refused(
    call: Any, fake: Fake, folders: tuple[Path, Path], auth: str, named: str
) -> None:
    fake.set(answer(), auth=auth)
    outcome = call()
    assert isinstance(outcome, OtherError)
    assert named in outcome.message
    assert "example.com" not in outcome.message
    assert fake.runs() == []
    assert "example.com" not in (folders[1] / "agent-runs.jsonl").read_text()


@pytest.mark.parametrize("hang", [True, False])
def test_processes_are_stopped(
    call: Any, fake: Fake, folders: tuple[Path, Path], hang: bool
) -> None:
    fake.set(answer() | {"child": True, "hang": hang})
    limit_seconds = HANG_LIMIT_SECONDS if hang else 60
    start = time.monotonic()
    outcome = call(time_limit=limit_seconds)
    elapsed = time.monotonic() - start

    if hang:
        assert isinstance(outcome, Timeout)
        assert limit_seconds <= elapsed < limit_seconds + 10
    else:
        # The child still holds stdout: that must not delay the return.
        assert isinstance(outcome, Success)
        assert elapsed < 30
    assert [alive(pid) for pid in pids(fake)] == [False, False]
    assert outcomes(folders) == [outcome.outcome]
    assert not Path(fake.runs()[0]["instructions_path"]).exists()


def test_interrupt_stops_processes(
    call: Any,
    fake: Fake,
    folders: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake.set(answer() | {"child": True, "hang": True})
    real_wait = process_tree._wait

    def interrupted(process: Any, deadline: float) -> int | None:
        if "-p" not in process.args:
            return real_wait(process, deadline)
        while not (fake.folder / "parent.pid").exists():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        time.sleep(0.1)
        raise KeyboardInterrupt

    monkeypatch.setattr(process_tree, "_wait", interrupted)
    with pytest.raises(KeyboardInterrupt):
        call()
    assert [alive(pid) for pid in pids(fake)] == [False, False]
    assert outcomes(folders) == ["other_error"]
    assert not Path(fake.runs()[0]["instructions_path"]).exists()


@pytest.mark.parametrize(
    "behaviour",
    [
        {"exit": 3, "stderr": "boom"},
        {"stdout": "this is not JSON\n[1]\n"},
        run(
            limit("API Error: 429 Too many requests", api_error_status=429),
            exit=1,
        ),
        run(event("allowed"), limit("429"), exit=1),
        answer() | {"exit": 2},
    ],
    ids=["no result", "unreadable", "429", "429 allowed", "exit code"],
)
def test_other_error_is_not_retried(
    call: Any, fake: Fake, folders: tuple[Path, Path], behaviour: dict[str, Any]
) -> None:
    fake.set(behaviour)
    outcome = call()
    assert isinstance(outcome, OtherError)
    assert outcome.message
    assert len(fake.runs()) == 1
    assert outcomes(folders) == ["other_error"]


@pytest.mark.parametrize("name", ["missing", "claude.cmd", "claude.bat"])
def test_program_that_cannot_be_used(
    call: Any, tmp_path: Path, folders: tuple[Path, Path], name: str
) -> None:
    program = tmp_path / name
    if name != "missing":
        program.write_text("@echo off\n")
        program.chmod(0o755)
    outcome = call(program=(str(program),))
    assert isinstance(outcome, OtherError)
    assert "Install" in outcome.message
    assert outcomes(folders) == ["other_error"]


def test_program_is_not_taken_from_a_relative_folder(
    call: Any, folders: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "claude.exe" if sys.platform == "win32" else "claude"
    planted = folders[0] / name
    planted.write_bytes(b"")
    planted.chmod(0o755)
    monkeypatch.chdir(folders[0])
    monkeypatch.setenv("PATH", os.pathsep.join([".", ""]))
    outcome = call(program=("claude",))
    assert isinstance(outcome, OtherError)
    assert "was not found" in outcome.message


@pytest.mark.parametrize(
    "text",
    ["You've hit your session limit", "Not logged in"],
)
def test_wording_in_a_normal_result(call: Any, fake: Fake, text: str) -> None:
    fake.set(answer(result=text, structured_output={"reply": text}))
    assert call() == Success({"reply": text})


@pytest.mark.parametrize("reads_web", [False, True])
def test_command_line_and_input(
    call: Any, fake: Fake, folders: tuple[Path, Path], reads_web: bool
) -> None:
    assert isinstance(call(reads_web=reads_web), Success)

    status, printed = fake.calls()
    assert status["arguments"] == ["auth", "status"]
    arguments = printed["arguments"]

    def value(flag: str) -> str:
        return str(arguments[arguments.index(flag) + 1])

    for flag in (
        "-p",
        "--verbose",
        "--no-session-persistence",
        "--strict-mcp-config",
    ):
        assert flag in arguments
    assert value("--output-format") == "stream-json"
    assert value("--model") == "haiku"
    assert json.loads(value("--json-schema")) == SCHEMA
    assert value("--setting-sources") == ""
    assert value("--permission-mode") == "bypassPermissions"
    assert value("--permission-prompts") == "none"
    # Nothing limits the folders, and only `--tools` ever limits the tools.
    for absent in (
        "--restricted",
        "--allowedTools",
        "--disallowedTools",
        "--disable-slash-commands",
        "--mcp-config",
        "--fallback-model",
        "--bare",
    ):
        assert absent not in arguments
    for text in ("Secret instructions", "The task text"):
        assert not any(text in argument for argument in arguments)

    assert printed["stdin"] == "The task text: Ünïcode 漢字 ✓\nsecond line"
    assert printed["instructions"] == "Secret instructions, naïve ✓"
    instructions = Path(printed["instructions_path"])
    assert not instructions.exists()
    assert not instructions.is_relative_to(folders[0])
    for each in (status, printed):
        assert Path(each["cwd"]).samefile(folders[0])


def test_web_role_gets_only_reading_and_web_tools(call: Any, fake: Fake) -> None:
    call(reads_web=True)

    (printed,) = fake.runs()
    arguments = printed["arguments"]
    assert arguments.count("--tools") == 1
    # `--tools` takes every value up to the next flag, so the list must end there.
    after = arguments[arguments.index("--tools") + 1 :]
    assert after == ["WebSearch,WebFetch,Read,Grep,Glob"]


def test_normal_role_keeps_every_tool(call: Any, fake: Fake) -> None:
    call(reads_web=False)

    (printed,) = fake.runs()
    flags = {"--tools", "--allowedTools", "--disallowedTools"}
    assert not flags & set(printed["arguments"])


def test_reads_web_must_be_given(fake: Fake, folders: tuple[Path, Path]) -> None:
    arguments: dict[str, Any] = {
        "role": "tester",
        "instructions": "instructions",
        "task": "task",
        "working_folder": folders[0],
        "model": "haiku",
        "time_limit": 60,
        "result_schema": SCHEMA,
        "data_dir": folders[1],
        "program": fake.program,
    }
    with pytest.raises(TypeError, match="reads_web"):
        run_role(**arguments)
    assert fake.calls() == []


@pytest.mark.parametrize("reads_web", [False, True])
def test_environment(
    call: Any, fake: Fake, monkeypatch: pytest.MonkeyPatch, reads_web: bool
) -> None:
    removed = [
        "CLAUDE_CODE_EVEN_MORE_DANGEROUSLY_SKIP_PERMISSIONS",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "AWS_BEARER_TOKEN_BEDROCK",
        "CLAUDECODE",
        "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB",
        "GITHUB_TOKEN",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_ACCESS_KEY_ID",
        "DB_PASSWORD",
        "POSTGRES_PASSWORD",
        "MYSQL_PWD",
        "GOOGLE_APPLICATION_CREDENTIALS",
        *(variable.name for variable in VARIABLES),
    ]
    for name in removed:
        monkeypatch.setenv(name, "from-the-parent")
    # Credentials recognized by their value, and what only looks like one.
    monkeypatch.setenv("INDEX_URL", "https://user:pass@example.com/simple")
    monkeypatch.setenv("SOMETHING", "sk-ant-test123")
    kept = {
        "HTTPS_PROXY": "http://user:pass@proxy:8080",
        "PLAIN_URL": "https://example.com:8080/a@b",
        "OLDPWD": "folder",
        "KEYBOARD": "us",
    }
    for name, value in kept.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "config")
    monkeypatch.setenv("CLAUDE_CODE_GIT_BASH_PATH", "bash")

    assert isinstance(call(reads_web=reads_web), Success)

    assert len(fake.calls()) == 2
    for each in fake.calls():
        environment = each["environment"]
        assert not set(removed) & set(environment)
        assert not {"INDEX_URL", "SOMETHING"} & set(environment)
        assert kept.items() <= environment.items()
        assert environment["CLAUDE_CONFIG_DIR"] == "config"
        assert environment["CLAUDE_CODE_GIT_BASH_PATH"] == "bash"
        assert environment["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
        assert environment["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
        assert environment["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
        assert environment["MAX_STRUCTURED_OUTPUT_RETRIES"] == "1"


@pytest.mark.parametrize(
    "changes",
    [
        {"role": ""},
        {"model": ""},
        {"model": "--bare"},
        {"time_limit": 0},
        {"time_limit": -1},
        {"time_limit": float("nan")},
        {"time_limit": float("inf")},
        {"working_folder": Path("not there")},
        {"working_folder": Path(__file__)},
        {"result_schema": {"type": "nothing"}},
    ],
)
def test_caller_mistakes(
    call: Any, fake: Fake, folders: tuple[Path, Path], changes: dict[str, Any]
) -> None:
    with pytest.raises(ValueError):
        call(**changes)
    assert fake.calls() == []
    assert not (folders[1] / "agent-runs.jsonl").exists()


def test_records_that_cannot_be_written(call: Any, fake: Fake, tmp_path: Path) -> None:
    with pytest.raises(OSError):
        call(data_dir=tmp_path / "no such folder")
    assert fake.calls() == []


@pytest.mark.parametrize(
    ("auth", "behaviour", "outcome"),
    [
        (SIGNED_IN, answer(), "success"),
        (SIGNED_IN, MISSING, "invalid_result"),
        (SIGNED_IN, answer() | {"child": True, "hang": True}, "timeout"),
        (SIGNED_IN, run(limit("You've hit your usage limit")), "plan_limit"),
        ('{"authMethod": "none"}', answer(), "not_signed_in"),
        (SIGNED_IN, {"exit": 1}, "other_error"),
    ],
)
def test_record_fields(
    call: Any,
    fake: Fake,
    folders: tuple[Path, Path],
    auth: str,
    behaviour: dict[str, Any],
    outcome: str,
) -> None:
    fake.set(behaviour, auth=auth)
    call(time_limit=HANG_LIMIT_SECONDS if outcome == "timeout" else 60)
    record = records(folders)[0]
    assert set(record) == FIELDS
    assert record["outcome"] == outcome


def test_usage_not_reported(call: Any, fake: Fake, folders: tuple[Path, Path]) -> None:
    final = result()
    del final["usage"], final["modelUsage"]
    fake.set(run(final))
    call()
    (record,) = records(folders)
    assert record["usage"] is None
    assert record["model_usage"] is None


@pytest.mark.parametrize(
    "behaviour",
    [
        {"exit": 1, "stderr": "bad key sk-ant-test123"},
        run(limit("key sk-ant-test123 rejected"), exit=1),
        run(limit("You've hit your usage limit · resets sk-ant-test123"), exit=1),
        run(limit("Not logged in sk-ant-test123"), exit=1),
    ],
)
def test_tokens_are_redacted(
    call: Any, fake: Fake, folders: tuple[Path, Path], behaviour: dict[str, Any]
) -> None:
    fake.set(behaviour)
    outcome = call()
    assert "sk-ant-test123" not in repr(outcome)
    assert "[redacted]" in repr(outcome)
    assert "sk-ant-test123" not in (folders[1] / "agent-runs.jsonl").read_text()


@pytest.mark.parametrize("after", [0, 440, 455, 489, 600])
def test_long_stderr_keeps_its_end_and_no_part_of_a_token(
    call: Any, fake: Fake, after: int
) -> None:
    stderr = "x" * 600 + " sk-ant-" + "SECRET" * 10 + " " + "y" * after + " the end"
    fake.set({"exit": 1, "stderr": stderr})
    outcome = call()
    assert isinstance(outcome, OtherError)
    assert outcome.message.endswith("the end")
    assert "SECRET" not in outcome.message


def test_reset_text_holds_no_part_of_a_token(call: Any, fake: Fake) -> None:
    text = "You've hit your usage limit sk-ant-a-resets-SECRET"
    fake.set(run(limit(text), exit=1))
    outcome = call()
    assert isinstance(outcome, PlanLimit)
    assert "SECRET" not in repr(outcome)


@pytest.mark.parametrize(
    ("messages", "outcome"),
    [
        ([event("rejected")], PlanLimit),
        ([], NotSignedIn),
    ],
)
def test_limit_and_sign_in_come_before_exhausted_retries(
    call: Any,
    fake: Fake,
    messages: list[dict[str, Any]],
    outcome: type[Outcome],
) -> None:
    final = result(
        subtype="error_max_structured_output_retries",
        is_error=True,
        structured_output=None,
        api_error_status=None if messages else 401,
    )
    fake.set(run(*messages, final, exit=1))
    assert isinstance(call(), outcome)
    assert len(fake.runs()) == 1
