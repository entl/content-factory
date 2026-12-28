"""The owner at the terminal."""

from typing import Protocol

from content_factory.production.ports import Declined
from content_factory.report import escape


class Keyboard(Protocol):
    def is_interactive(self) -> bool:
        """Whether a person can answer."""
        ...

    def discard_pending(self) -> None: ...

    def read_line(self) -> str: ...


class Console:
    def __init__(self, keyboard: Keyboard) -> None:
        self._keyboard = keyboard

    def tell(self, message: str) -> None:
        print("\n".join(map(escape, message.split("\n"))), flush=True)

    def confirm(self, question: str) -> bool:
        """True only for `yes`, typed after the question appeared.

        Raises Declined, without asking, when nobody can type an answer.
        """
        if not self._keyboard.is_interactive():
            raise Declined(
                "standard input is not an interactive terminal, so no yes can be "
                "typed; run the command in a terminal window"
            )
        self._keyboard.discard_pending()
        print(question, end="", flush=True)
        return self._keyboard.read_line().strip() == "yes"
