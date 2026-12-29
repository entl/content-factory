"""The Markdown format of a trend file (docs/trends.md)."""

from collections import deque
from collections.abc import Iterable
from datetime import date

from content_factory.trends.errors import InvalidTrend
from content_factory.trends.model import Detail, Evidence, Stage, Trend

_ITEM = "- "
_EVIDENCE = "Evidence"


def render(trend: Trend) -> str:
    blocks = [
        f"# {trend.name}",
        f"Stage: {trend.stage}\nLast seen: {trend.last_seen.isoformat()}",
    ]
    for detail in Detail:
        blocks.append(_section(detail, trend.details.get(detail, ())))
    evidence = (
        f"{item.seen.isoformat()} {item.address} {item.text}" for item in trend.evidence
    )
    blocks.append(_section(_EVIDENCE, evidence))
    return "\n\n".join(blocks) + "\n"


def parse(text: str) -> Trend:
    """Raises `InvalidTrend` for anything `render` would not have written.

    Only CRLF line ends and extra blank lines are accepted besides.
    """
    lines = _filled_lines(text)
    remaining = deque(lines)
    name = _after(remaining, "# ", "the title")
    stage = _stage(_after(remaining, "Stage: ", "the stage"))
    last_seen = _date(_after(remaining, "Last seen: ", "the last-seen date"))
    details = {detail: _items(remaining, detail) for detail in Detail}
    evidence = tuple(_evidence(item) for item in _items(remaining, _EVIDENCE))
    if remaining:
        raise InvalidTrend("there is a line where none belongs")
    trend = Trend(name, stage, last_seen, evidence, details)
    if _filled_lines(render(trend)) != lines:
        raise InvalidTrend("a value is not written as the format has it")
    return trend


def _section(heading: str, items: Iterable[str]) -> str:
    return "\n".join((f"## {heading}", *(f"{_ITEM}{item}" for item in items)))


def _filled_lines(text: str) -> list[str]:
    # Only "\n" ends a line: any other break inside a value makes it damaged.
    return [line for line in text.replace("\r\n", "\n").split("\n") if line.strip()]


def _after(lines: deque[str], start: str, what: str) -> str:
    if not lines or not lines[0].startswith(start):
        raise InvalidTrend(f"{what} is missing or out of place")
    return lines.popleft().removeprefix(start)


def _items(lines: deque[str], heading: str) -> tuple[str, ...]:
    if not lines or lines.popleft() != f"## {heading}":
        raise InvalidTrend(f"the heading ## {heading} is missing or out of place")
    items = []
    while lines and lines[0].startswith(_ITEM):
        items.append(lines.popleft().removeprefix(_ITEM))
    return tuple(items)


def _stage(value: str) -> Stage:
    try:
        return Stage(value)
    except ValueError:
        raise InvalidTrend("the stage is not rising, peak or fading") from None


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise InvalidTrend("a date is not a real date written YYYY-MM-DD") from None


def _evidence(item: str) -> Evidence:
    parts = item.split(" ", 2)
    if len(parts) != 3:
        raise InvalidTrend("an evidence line lacks a date, an address or a text")
    seen, address, text = parts
    return Evidence(_date(seen), address, text)
