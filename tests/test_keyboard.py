"""What counts as a terminal, and what was typed too early."""

import subprocess
import sys
from pathlib import Path

import pytest

from content_factory.production.console import Console
from content_factory.production.keyboard import TerminalKeyboard
from content_factory.production.ports import Declined

IS_INTERACTIVE = """
from content_factory.production.keyboard import TerminalKeyboard
print(TerminalKeyboard().is_interactive())
"""


@pytest.mark.parametrize("stdin", [subprocess.DEVNULL, subprocess.PIPE])
def test_redirected_input_is_not_a_terminal(stdin: int) -> None:
    command = [sys.executable, "-c", IS_INTERACTIVE]
    result = subprocess.run(command, stdin=stdin, capture_output=True, check=True)
    assert result.stdout.strip() == b"False"


def test_a_piped_yes_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    piped = tmp_path / "answer"
    piped.write_text("yes\n")
    with piped.open() as stdin:
        monkeypatch.setattr(sys, "stdin", stdin)
        with pytest.raises(Declined, match="not an interactive terminal"):
            Console(TerminalKeyboard()).confirm("Buy? ")


def test_missing_input_is_not_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", None)
    assert not TerminalKeyboard().is_interactive()


if sys.platform == "win32":
    # A console of its own, hidden, into which the child types for itself.
    IN_A_CONSOLE = """
import ctypes, msvcrt, sys
from ctypes import wintypes
from pathlib import Path
from content_factory.production.keyboard import TerminalKeyboard


class Key(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD),
                ("key", wintypes.WORD), ("scan", wintypes.WORD),
                ("char", wintypes.WCHAR), ("control", wintypes.DWORD)]


class Record(ctypes.Structure):
    _fields_ = [("type", wintypes.WORD), ("event", Key)]


def type_line(text):
    records = (Record * (len(text) + 1))(
        *[Record(1, Key(True, 1, 13 if c == "\\r" else 0, 0, c, 0))
          for c in text + "\\r"]
    )
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
    written = wintypes.DWORD()
    assert ctypes.WinDLL("kernel32").WriteConsoleInputW(
        handle, records, len(records), ctypes.byref(written)
    )


sys.stdin = open("CONIN$")
keyboard = TerminalKeyboard()
interactive = keyboard.is_interactive()
type_line("yes")
keyboard.discard_pending()
type_line("after")
answer = keyboard.read_line().strip()
Path(sys.argv[1]).write_text(f"{interactive} {answer}")
"""

    def test_a_console_forgets_what_was_typed_early(tmp_path: Path) -> None:
        hidden = subprocess.STARTUPINFO(
            dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE
        )
        result = tmp_path / "result"
        subprocess.run(
            [sys.executable, "-c", IN_A_CONSOLE, str(result)],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
            startupinfo=hidden,
            timeout=60,
            check=True,
        )
        assert result.read_text() == "True after"

else:

    def test_a_terminal_forgets_what_was_typed_early(
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import os
        import pty
        import select

        terminal, device = pty.openpty()
        with open(device) as stdin:
            monkeypatch.setattr(sys, "stdin", stdin)
            keyboard = TerminalKeyboard()
            assert keyboard.is_interactive()
            os.write(terminal, b"yes\n")
            assert select.select([device], [], [], 10)[0]  # it has arrived

            keyboard.discard_pending()

            os.write(terminal, b"after\n")
            assert keyboard.read_line() == "after\n"
        os.close(terminal)
