"""Run one agent role through `claude -p` (docs/spec.md section 3, "Agent runs").

No call ever asks for permission. A role that reads the web or comments gets only
web and reading tools, which reach no file outside its working folder, and a
folder-only one gets the reading tools alone; any other role gets every tool,
approved in advance (`role_access.py`, and "Agent roles" in
AGENTS.md). Neither gets the owner's Claude Code settings. Every attempt adds a
line to `agent-runs.jsonl` in the data folder.
"""

import contextlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, ClassVar

from jsonschema.exceptions import SchemaError, best_match
from jsonschema.validators import validator_for

from content_factory import process_tree
from content_factory.environment import filtered_environment
from content_factory.role_access import Access, access_for

CLAUDE: tuple[str, ...] = ("claude",)
RECORDS_FILE = "agent-runs.jsonl"


@dataclass(frozen=True)
class Success:
    outcome: ClassVar[str] = "success"
    result: Any


@dataclass(frozen=True)
class InvalidResult:
    outcome: ClassVar[str] = "invalid_result"
    message: str


@dataclass(frozen=True)
class Timeout:
    outcome: ClassVar[str] = "timeout"
    message: str


@dataclass(frozen=True)
class PlanLimit:
    """The Claude plan is used up for now. This is a wait, not a failure."""

    outcome: ClassVar[str] = "plan_limit"
    message: str
    resets_at: datetime | None
    reset_text: str | None


@dataclass(frozen=True)
class NotSignedIn:
    outcome: ClassVar[str] = "not_signed_in"
    message: str


@dataclass(frozen=True)
class OtherError:
    outcome: ClassVar[str] = "other_error"
    message: str


Outcome = Success | InvalidResult | Timeout | PlanLimit | NotSignedIn | OtherError

_SET = {
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "MAX_STRUCTURED_OUTPUT_RETRIES": "1",
}

_SIGN_IN_ERRORS = (
    "Not logged in",
    "Login expired",
    "Login reached its time limit",
    "Failed to authenticate",
    "OAuth token revoked",
)
_PLAN_LIMIT = re.compile(r"You['’]ve hit your [^\n]*?\blimit\b")
_RESET_TEXT = re.compile(r"\bresets\b[ \t]*(.+)")
_TOKEN = re.compile(r"sk-ant-\S+")
_MESSAGE_LENGTH = 500


@dataclass(frozen=True)
class _Request:
    instructions: str
    task: str
    working_folder: Path
    model: str
    time_limit: float
    result_schema: dict[str, Any]
    access: Access
    program: tuple[str, ...]
    max_turns: int | None
    check: Callable[[Any], str | None] | None


@dataclass(frozen=True)
class _Attempt:
    outcome: Outcome
    usage: Any = None
    model_usage: Any = None


def sign_in_problem(time_limit: float) -> str | None:
    """Why no role could be run now, or None.

    It runs no role and uses nothing of the plan.
    """
    program = _program(CLAUDE)
    if isinstance(program, OtherError):
        return program.message
    try:
        with tempfile.TemporaryDirectory(prefix="content-factory-check-") as folder:
            refused = _check_sign_in(
                program,
                _environment(),
                Path(folder),
                Path(folder),
                time.monotonic() + time_limit,
                time_limit,
            )
    except OSError as error:
        return _other(f"could not run {CLAUDE[0]}: {error}").message
    return None if refused is None else refused.message


def run_role(
    *,
    role: str,
    instructions: str,
    task: str,
    working_folder: Path,
    model: str,
    time_limit: float,
    result_schema: dict[str, Any],
    reads_web: bool,
    data_dir: Path,
    program: Sequence[str] | None = None,
    run: str | None = None,
    max_turns: int | None = None,
    check: Callable[[Any], str | None] | None = None,
    folder_only: bool = False,
) -> Outcome:
    """Run a role, and once more if its result is invalid.

    `reads_web` must be true for a role that reads web pages or viewer comments,
    including text collected or pasted by someone else. `folder_only` narrows the
    run to reading its working folder: no web, shell or writing. `time_limit` is
    in seconds
    and applies to each attempt. `program` is the command that stands for `claude`,
    and `run` names the production run the records belong to. A confined role can
    read what is in `working_folder`, so one that would expose credentials is refused.
    `max_turns` limits Claude's turns in each attempt. `check` says why a result
    that fits the schema is still invalid, or None.
    Raises ValueError for invalid arguments and OSError when the run cannot be
    recorded; neither starts a process.
    """
    if not role.strip():
        raise ValueError("the role name is empty")
    if not model.strip() or model.startswith("-"):
        raise ValueError("the model must be a name")
    if not (time_limit > 0 and math.isfinite(time_limit)):
        raise ValueError("the time limit must be a positive number of seconds")
    if not working_folder.is_dir():
        raise ValueError(f"the working folder is not a folder: {working_folder}")
    access = access_for(reads_web, folder_only)
    folder = access.folder(working_folder)
    try:
        validator_for(result_schema).check_schema(result_schema)
    except SchemaError as error:
        raise ValueError(f"invalid result schema: {error.message}") from None

    request = _Request(
        instructions=instructions,
        task=task,
        working_folder=folder,
        model=model,
        time_limit=time_limit,
        result_schema=result_schema,
        access=access,
        program=tuple(CLAUDE if program is None else program),
        max_turns=max_turns,
        check=check,
    )
    outcome = _recorded_attempt(request, data_dir, role, 1, run)
    if isinstance(outcome, InvalidResult):
        outcome = _recorded_attempt(request, data_dir, role, 2, run)
    return outcome


def _recorded_attempt(
    request: _Request, data_dir: Path, role: str, number: int, run: str | None
) -> Outcome:
    # Opened first: nothing runs that cannot be recorded.
    with (data_dir / RECORDS_FILE).open("a", encoding="utf-8", newline="\n") as file:
        started_at = datetime.now(UTC)
        start = time.monotonic()
        # What is recorded when the attempt is interrupted.
        attempt = _Attempt(OtherError("interrupted"))
        try:
            # Kept before the check, so that a failing check loses no usage.
            attempt = _attempt(request, start + request.time_limit)
            attempt = _checked(request, attempt)
        finally:
            record = {
                "started_at": started_at.isoformat(),
                "run": run,
                "role": role,
                "attempt": number,
                "model": request.model,
                "duration_seconds": round(time.monotonic() - start, 3),
                "usage": attempt.usage,
                "model_usage": attempt.model_usage,
                "outcome": attempt.outcome.outcome,
            }
            file.write(json.dumps(record) + "\n")
    return attempt.outcome


def _checked(request: _Request, attempt: _Attempt) -> _Attempt:
    outcome = attempt.outcome
    if request.check is None or not isinstance(outcome, Success):
        return attempt
    problem = request.check(outcome.result)
    if problem is None:
        return attempt
    return replace(attempt, outcome=InvalidResult(_message(problem)))


def _program(command: Sequence[str]) -> list[str] | OtherError:
    """The command with the program's absolute path, or why it cannot be run."""
    name = command[0]
    executable = _resolve(name)
    if executable is None or Path(executable).suffix.lower() in (".cmd", ".bat"):
        found = "was not found" if executable is None else "is a batch file"
        return _other(
            f"{name} {found}. Install the native build of Claude Code: "
            "https://code.claude.com/docs/en/setup"
        )
    return [executable, *command[1:]]


def _environment() -> dict[str, str]:
    return filtered_environment() | _SET


def _attempt(request: _Request, deadline: float) -> _Attempt:
    program = _program(request.program)
    if isinstance(program, OtherError):
        return _Attempt(program)
    environment = _environment() | dict(request.access.environment)
    try:
        with tempfile.TemporaryDirectory(prefix="content-factory-agent-") as temporary:
            folder = Path(temporary)
            refused = _check_sign_in(
                program,
                environment,
                request.working_folder,
                folder,
                deadline,
                request.time_limit,
            )
            if refused is not None:
                return _Attempt(refused)
            return _run_print(program, request, environment, folder, deadline)
    except OSError as error:
        return _Attempt(_other(f"could not run {request.program[0]}: {error}"))


def _resolve(name: str) -> str | None:
    """The absolute path of the program, never taken from a relative folder."""
    if os.path.dirname(name):
        return shutil.which(os.path.abspath(name))
    # `which(name)` would look in the current directory first on Windows.
    for directory in os.get_exec_path():
        if os.path.isabs(directory):
            found = shutil.which(os.path.join(directory, name))
            if found is not None:
                return found
    return None


def _check_sign_in(
    program: list[str],
    environment: dict[str, str],
    working_folder: Path,
    folder: Path,
    deadline: float,
    time_limit: float,
) -> NotSignedIn | OtherError | Timeout | None:
    """Why the role must not be run, or None when it would use the plan."""
    with (folder / "auth").open("w+b") as output:
        code = process_tree.run(
            [*program, "auth", "status"],
            cwd=working_folder,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.DEVNULL,
            deadline=deadline,
        )
        if code is None:
            return _timeout(time_limit)
        try:
            method = json.loads(_read(output))["authMethod"]
        except (ValueError, KeyError, TypeError):
            method = None
    if method == "claude.ai":
        return None
    if method == "none":
        return NotSignedIn("Claude Code is not signed in. Run: claude auth login")
    if not isinstance(method, str):
        return _other("could not read the sign-in method from claude auth status")
    return _other(
        f"Claude Code would sign in with {method!r}, not with the Claude plan (claude.ai)"
    )


def _run_print(
    program: list[str],
    request: _Request,
    environment: dict[str, str],
    folder: Path,
    deadline: float,
) -> _Attempt:
    instructions = folder / "instructions.md"
    instructions.write_bytes(request.instructions.encode("utf-8"))
    task = folder / "task.md"
    task.write_bytes(request.access.task(request.task).encode("utf-8"))
    command = [
        *program,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--no-session-persistence",
        "--model",
        request.model,
        "--json-schema",
        json.dumps(request.result_schema),
        "--system-prompt-file",
        str(instructions),
        # No settings, hooks, skills or agents of the owner or of the folder.
        "--setting-sources",
        "",
        "--strict-mcp-config",
        *request.access.arguments,
    ]
    if request.max_turns is not None:
        command += ["--max-turns", str(request.max_turns)]
    # Files, not pipes: a child that keeps a pipe open cannot delay the return.
    with (
        task.open("rb") as stdin,
        (folder / "stdout").open("w+b") as stdout,
        (folder / "stderr").open("w+b") as stderr,
    ):
        code = process_tree.run(
            command,
            cwd=request.working_folder,
            env=environment,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            deadline=deadline,
        )
        messages = _messages(_read(stdout))
        errors = _read(stderr)
    results = [message for message in messages if message.get("type") == "result"]
    final = results[-1] if results else {}
    if code is None:
        outcome: Outcome = _timeout(request.time_limit)
    else:
        outcome = _judge(request, messages, final, code, errors)
    return _Attempt(outcome, final.get("usage"), final.get("modelUsage"))


def _read(file: IO[bytes]) -> str:
    file.seek(0)
    return file.read().decode("utf-8", errors="replace")


def _messages(output: str) -> list[dict[str, Any]]:
    messages = []
    # Not splitlines(): JSON strings may hold other line separators unescaped.
    for line in output.split("\n"):
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict):
            messages.append(message)
    return messages


def _judge(
    request: _Request,
    messages: list[dict[str, Any]],
    final: dict[str, Any],
    code: int,
    errors: str,
) -> Outcome:
    if not final:
        start = f"claude exited with code {code} without a result. "
        # Redacted first: a cut through a token would hide it from the pattern.
        # The end of stderr is kept, as that is where the error is.
        detail = _redact(errors).strip()[-(_MESSAGE_LENGTH - len(start)) :]
        return _other(start + detail)

    subtype = final.get("subtype")
    exhausted = subtype == "error_max_structured_output_retries"
    failed = final.get("is_error") is True or subtype != "success"
    structured = final.get("structured_output")
    validator = validator_for(request.result_schema)(request.result_schema)
    invalid = (
        None if structured is None else best_match(validator.iter_errors(structured))
    )

    if not failed and code == 0 and structured is not None and invalid is None:
        return Success(structured)

    if failed:
        texts = _error_texts(final)
        text = "\n".join(texts)
        rejected = _rejected_limits(messages)
        if rejected or any(_PLAN_LIMIT.match(each) for each in texts):
            return _plan_limit(text, rejected)
        if final.get("api_error_status") == 401 or any(
            each.startswith(_SIGN_IN_ERRORS) for each in texts
        ):
            return NotSignedIn(_message(text or "Claude Code is not signed in"))
        if not exhausted:
            return _other(f"claude reported an error: {text or f'subtype {subtype}'}")

    if exhausted or code == 0:
        if structured is None:
            return InvalidResult("the run gave no structured result")
        if invalid is not None:
            return InvalidResult(
                _message(
                    f"the result breaks the schema at {invalid.json_path} "
                    f"({invalid.validator})"
                )
            )
        return InvalidResult("Claude Code gave up on a valid structured result")
    return _other(f"claude exited with code {code}")


def _error_texts(final: dict[str, Any]) -> list[str]:
    errors = final.get("errors")
    listed = errors if isinstance(errors, list) else []
    return [text for text in (final.get("result"), *listed) if isinstance(text, str)]


def _rejected_limits(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    infos = [
        message.get("rate_limit_info")
        for message in messages
        if message.get("type") == "rate_limit_event"
    ]
    return [
        info
        for info in infos
        if isinstance(info, dict) and info.get("status") == "rejected"
    ]


def _plan_limit(text: str, rejected: list[dict[str, Any]]) -> PlanLimit:
    resets_at = None
    seconds = rejected[-1].get("resetsAt") if rejected else None
    if isinstance(seconds, int | float) and not isinstance(seconds, bool):
        with contextlib.suppress(OverflowError, ValueError, OSError):
            resets_at = datetime.fromtimestamp(seconds, UTC) if seconds > 0 else None
    found = _RESET_TEXT.search(_redact(text))
    return PlanLimit(
        _message(text or "the Claude plan limit is reached"),
        resets_at,
        _message(found.group(1).strip()) if found else None,
    )


def _message(text: str) -> str:
    """Short, and without anything that looks like a token."""
    return _redact(text).strip()[:_MESSAGE_LENGTH]


def _redact(text: str) -> str:
    return _TOKEN.sub("[redacted]", text)


def _other(text: str) -> OtherError:
    return OtherError(_message(text))


def _timeout(time_limit: float) -> Timeout:
    return Timeout(f"no result within {time_limit:g} seconds")
