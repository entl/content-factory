"""`content-factory serve` on made-up children, for tests of the whole command.

`python serve_fake.py <port> [<worker argument>...]`. Without worker arguments it
is `serve --api-only`. With them the whole `serve` runs: the worker is
`python <worker arguments>`, the bot is a stand-in that only waits (or what the
JSON list in `FAKE_BOT` names), and the startup check asks a fake `claude`,
Telegram and Postiz. Settings of those services are made up, whatever `.env`
says; `DATA_DIR` and `DATABASE_URL` are not, and `DATA_DIR` needs a content
policy and a voice list. `FAKE_WEB_DIR`, when set, is served as the built web UI
instead of the checkout's. The collection's sources are always made-up ones; with
`FAKE_HANGING_SOURCE`, a file name, one of them collects until it is stopped and
makes that file when it starts. `fake_worker.py` says how to run it with the fake
pipeline, escalations included.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

from collection_fakes import served_sources
from fake_postiz import listening
from fake_telegram import FakeTelegram
from fakes import Fake
from ready_line import POSTIZ_API_KEY, SETTINGS

from content_factory import agent_run, cli
from content_factory.api import command
from content_factory.collection import command as collection_command
from content_factory.settings import VARIABLES, is_set
from content_factory.telegram import https_client

_WAITING_BOT = ("-c", "import time; time.sleep(600)")


def _let_ctrl_c_through() -> None:
    """A test run may have started with Ctrl+C switched off, which is inherited."""
    if sys.platform == "win32":
        import ctypes

        ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, False)


def _fake_the_services(postiz_url: str) -> None:
    claude = Fake(Path(tempfile.mkdtemp(prefix="fake-claude-")) / "control")
    agent_run.CLAUDE = claude.program
    limits = {
        "ELEVENLABS_MONTHLY_CREDITS",
        "VOICE_MAX_CREDITS_PER_TAKE",
        "SFX_MAX_CREDITS_PER_EPISODE",
    }
    for variable in VARIABLES:
        name = variable.name
        # A test sets the limits it looks at; nothing else may reach a service.
        if name in SETTINGS and not (name in limits and is_set(variable)):
            os.environ[name] = SETTINGS[name]
    os.environ["POSTIZ_URL"] = postiz_url
    os.environ["POSTIZ_API_KEY"] = POSTIZ_API_KEY


def main(port: str, *worker: str) -> int:
    _let_ctrl_c_through()
    if web_dir := os.environ.get("FAKE_WEB_DIR"):
        command.WEB_DIR = Path(web_dir)
    collection_command.sources = lambda: served_sources(
        os.environ.get("FAKE_HANGING_SOURCE")
    )
    # Also without a worker: nothing here may reach the real Telegram.
    https_client.HTTPSConnection = FakeTelegram()  # type: ignore[attr-defined, assignment]
    if not worker:
        return cli.main(["serve", "--port", port, "--api-only"])
    command.WORKER_COMMAND = [sys.executable, *worker]
    bot = os.environ.get("FAKE_BOT")
    command.BOT_COMMAND = [sys.executable, *(json.loads(bot) if bot else _WAITING_BOT)]
    with listening() as postiz:
        _fake_the_services(postiz.url)
        return cli.main(["serve", "--port", port])


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
