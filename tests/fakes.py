"""What tests tell fake_claude.py to do, and what it saw."""

import json
import sys
from pathlib import Path
from typing import Any

SIGNED_IN = json.dumps({"loggedIn": True, "authMethod": "claude.ai"})
USAGE = {"input_tokens": 3, "output_tokens": 5}
MODEL_USAGE = {"claude-haiku": {"inputTokens": 3}}


def init(*tools: str) -> dict[str, Any]:
    return {"type": "system", "subtype": "init", "tools": list(tools)}


def result(**fields: Any) -> dict[str, Any]:
    """A final message; by default a valid answer to `{"reply": <string>}`."""
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "structured_output": {"reply": "ok"},
        "usage": USAGE,
        "modelUsage": MODEL_USAGE,
    } | fields


def run(*messages: dict[str, Any], **behaviour: Any) -> dict[str, Any]:
    """One `claude -p` run that prints these messages."""
    lines = "".join(json.dumps(message) + "\n" for message in messages)
    return {"stdout": lines} | behaviour


def answer(**fields: Any) -> dict[str, Any]:
    return run(init("StructuredOutput"), result(**fields))


class Fake:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir()
        script = Path(__file__).with_name("fake_claude.py")
        self.program = (sys.executable, str(script), str(folder))
        self.set(answer())

    def set(self, *runs: dict[str, Any], auth: str = SIGNED_IN) -> None:
        scenario = {"auth": auth, "runs": list(runs)}
        (self.folder / "scenario.json").write_text(
            json.dumps(scenario), encoding="utf-8"
        )

    def calls(self) -> list[dict[str, Any]]:
        path = self.folder / "calls.jsonl"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def runs(self) -> list[dict[str, Any]]:
        """The `claude -p` calls."""
        return [call for call in self.calls() if "-p" in call["arguments"]]
