"""A stand-in for `claude`: `python fake_claude.py <control folder> <arguments>`.

`scenario.json` in the control folder says what to answer. Every call adds a line
to `calls.jsonl` there.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

# The child inherits stdout and outlives its parent unless it is stopped. On
# Linux it also leaves the process group, as Claude Code's shell commands do.
CHILD = """
import os, sys, time
from pathlib import Path
Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(60)
"""


def main() -> int:
    control = Path(sys.argv[1])
    arguments = sys.argv[2:]
    scenario = json.loads((control / "scenario.json").read_text(encoding="utf-8"))
    calls = control / "calls.jsonl"
    earlier = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []

    call = {"arguments": arguments, "environment": dict(os.environ), "cwd": os.getcwd()}
    call["files"] = os.listdir()
    call["tree"] = sorted(
        path.as_posix() for path in Path().rglob("*") if path.is_file()
    )
    if "-p" in arguments:
        path = arguments[arguments.index("--system-prompt-file") + 1]
        call["instructions_path"] = path
        call["instructions"] = Path(path).read_bytes().decode("utf-8")
        call["stdin"] = sys.stdin.buffer.read().decode("utf-8")
    with calls.open("a", encoding="utf-8") as file:
        file.write(json.dumps(call) + "\n")

    if "-p" not in arguments:
        sys.stdout.write(scenario["auth"])
        return 1 if '"none"' in scenario["auth"] else 0

    number = sum('"-p"' in line for line in earlier)
    run = scenario["runs"][min(number, len(scenario["runs"]) - 1)]
    # Files the role writes, by path from its working folder.
    for name, content in run.get("writes", {}).items():
        Path(name).write_bytes(content.encode("utf-8"))
    sys.stdout.buffer.write(run.get("stdout", "").encode("utf-8"))
    sys.stdout.flush()
    sys.stderr.write(run.get("stderr", ""))
    if run.get("child"):
        pid_file = control / "child.pid"
        subprocess.Popen(
            [sys.executable, "-c", CHILD, str(pid_file)], start_new_session=True
        )
        while not (pid_file.exists() and pid_file.read_text()):
            time.sleep(0.02)
        (control / "parent.pid").write_text(str(os.getpid()))
    if run.get("hang"):
        time.sleep(60)
    return int(run.get("exit", 0))


if __name__ == "__main__":
    sys.exit(main())
