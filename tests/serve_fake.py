"""`content-factory serve` with a made-up worker, for tests of the whole command.

`python serve_fake.py <port> [<worker argument>...]`. Without worker arguments
the command runs as shipped. `FAKE_WEB_DIR`, when set, is served as the built web
UI instead of the checkout's. `fake_worker.py` says how to run it with the fake
pipeline, escalations included.
"""

import os
import sys
from pathlib import Path

from content_factory import cli
from content_factory.api import command


def _let_ctrl_c_through() -> None:
    """A test run may have started with Ctrl+C switched off, which is inherited."""
    if sys.platform == "win32":
        import ctypes

        ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, False)


def main(port: str, *worker: str) -> int:
    _let_ctrl_c_through()
    if worker:
        command.WORKER_COMMAND = [sys.executable, *worker]
    if web_dir := os.environ.get("FAKE_WEB_DIR"):
        command.WEB_DIR = Path(web_dir)
    return cli.main(["serve", "--port", port])


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
