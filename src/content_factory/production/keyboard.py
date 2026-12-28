"""Standard input, when a person types into it at a terminal."""

import os
import sys

if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.LPDWORD]
    _kernel32.FlushConsoleInputBuffer.argtypes = [wintypes.HANDLE]

    def _is_terminal(descriptor: int) -> bool:
        # Not isatty(): that is also true for NUL. Only a console has a mode.
        mode = wintypes.DWORD()
        handle = msvcrt.get_osfhandle(descriptor)
        return bool(_kernel32.GetConsoleMode(handle, ctypes.byref(mode)))

    def _discard_input(descriptor: int) -> None:
        handle = msvcrt.get_osfhandle(descriptor)
        if not _kernel32.FlushConsoleInputBuffer(handle):
            raise ctypes.WinError(ctypes.get_last_error())

else:
    import termios

    def _is_terminal(descriptor: int) -> bool:
        return os.isatty(descriptor)

    def _discard_input(descriptor: int) -> None:
        try:
            termios.tcflush(descriptor, termios.TCIFLUSH)
        except termios.error as error:  # not an OSError
            raise OSError(*error.args) from None


class TerminalKeyboard:
    def is_interactive(self) -> bool:
        try:
            return _is_terminal(sys.stdin.fileno())
        except (OSError, ValueError, AttributeError):  # closed or missing input
            return False

    def discard_pending(self) -> None:
        """Forget what was typed and not yet read."""
        _discard_input(sys.stdin.fileno())

    def read_line(self) -> str:
        """The next line, or "" when there is none."""
        try:
            return sys.stdin.readline()
        except (OSError, ValueError, AttributeError):
            return ""
