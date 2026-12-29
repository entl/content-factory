"""A stand-in for a child of `serve`: `python stand_in.py <folder> <name>`.

It writes its process id to `<name>.pid` in the folder and starts a program
whose id goes to `<name>.child.pid`. It ends at once when `end-<name>` is there.
Once `go` is there, it writes the credit limits it sees to `<name>.limits`.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from content_factory.settings import (
    ELEVENLABS_MONTHLY_CREDITS,
    SFX_MAX_CREDITS_PER_EPISODE,
    VOICE_MAX_CREDITS_PER_TAKE,
    load_settings,
)

_CHILD = """
import os, sys, time
from pathlib import Path
Path(sys.argv[1] + ".tmp").write_text(str(os.getpid()))
os.replace(sys.argv[1] + ".tmp", sys.argv[1])
time.sleep(120)
"""
_LIMITS = (
    ELEVENLABS_MONTHLY_CREDITS,
    VOICE_MAX_CREDITS_PER_TAKE,
    SFX_MAX_CREDITS_PER_EPISODE,
)


def _write(path: Path, text: str) -> None:
    """At once, so that a test that sees the file reads all of it."""
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(text)
    os.replace(temporary, path)


def main(folder: Path, name: str) -> None:
    print(f"stand-in {name} started", flush=True)
    if (folder / f"end-{name}").exists():
        return
    _write(folder / f"{name}.pid", str(os.getpid()))
    subprocess.Popen(
        [sys.executable, "-c", _CHILD, str(folder / f"{name}.child.pid")],
        start_new_session=True,
    )
    while not (folder / "go").exists():
        time.sleep(0.05)
    settings = load_settings(*_LIMITS)
    seen = {limit.name: settings[limit] for limit in _LIMITS}
    _write(folder / f"{name}.limits", json.dumps(seen))
    time.sleep(120)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
