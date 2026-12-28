"""The owner at the terminal."""

import sys

from content_factory.report import escape


class Console:
    def tell(self, message: str) -> None:
        print("\n".join(map(escape, message.split("\n"))), flush=True)

    def confirm(self, question: str) -> bool:
        """True only for a typed `yes`; no input available is a no."""
        print(question, end="", flush=True)
        try:
            answer = sys.stdin.readline()
        except (OSError, ValueError, AttributeError):  # closed or missing input
            answer = ""
        return answer.strip() == "yes"
