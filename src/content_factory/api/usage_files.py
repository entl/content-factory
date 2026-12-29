"""The usage sources in the data folder and on its drive. Nothing takes a lock."""

import json
import math
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, get_args

from content_factory.agent_run import RECORDS_FILE
from content_factory.api.usage import RecordedRuns
from content_factory.api.usage_views import AgentRunView, DiskSpace
from content_factory.ledger import LEDGER_FILE, LEDGER_FOLDER, Ledger
from content_factory.storage.records import AgentOutcome


class UsageFiles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self.records_file = data_dir / RECORDS_FILE
        self.ledger_file = data_dir / LEDGER_FOLDER / LEDGER_FILE

    def agent_runs(self) -> RecordedRuns:
        try:
            content = self.records_file.read_bytes()
        except FileNotFoundError:
            return RecordedRuns([], 0)
        runs: list[AgentRunView] = []
        skipped = 0
        for line in content.split(b"\n"):
            if not line.strip():
                continue
            try:
                runs.append(_run(json.loads(line)))
            # RecursionError: deeply nested; OverflowError: a huge duration.
            except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
                skipped += 1
        return RecordedRuns(runs, skipped)

    def credits_used(self, now: datetime) -> int:
        return Ledger(self.ledger_file).month_credits(now)

    def disk_space(self) -> DiskSpace:
        usage = shutil.disk_usage(self._data_dir)
        return DiskSpace(free_bytes=usage.free, total_bytes=usage.total)


def _run(record: Any) -> AgentRunView:
    """Raises when a field that is shown is missing or of the wrong type."""
    started_at = datetime.fromisoformat(record["started_at"])
    if started_at.tzinfo is None:
        raise ValueError("a time without a zone")
    duration = record["duration_seconds"]
    if type(duration) not in (int, float) or not 0 <= duration < math.inf:
        raise ValueError("not a duration")
    outcome = record["outcome"]
    if outcome not in get_args(AgentOutcome):
        raise ValueError("not an outcome")
    input_tokens, output_tokens = _tokens(record.get("usage"))
    return AgentRunView(
        started_at=started_at,
        role=_text(record["role"]),
        model=_text(record["model"]),
        attempt=_count(record["attempt"]),
        duration_seconds=float(duration),
        outcome=outcome,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


def _tokens(usage: Any) -> tuple[int, int] | tuple[None, None]:
    """Input and output of Claude Code's usage object, when it has them."""
    if not isinstance(usage, dict):
        return None, None
    try:
        cached = (
            usage.get(name)
            for name in ("cache_creation_input_tokens", "cache_read_input_tokens")
        )
        input_tokens = _count(usage["input_tokens"]) + sum(
            _count(each) for each in cached if each is not None
        )
        return input_tokens, _count(usage["output_tokens"])
    except (ValueError, KeyError):
        return None, None


def _count(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("not a count")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("not a text")
    value.encode()  # a lone surrogate could not be sent
    return value
