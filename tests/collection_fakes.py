"""Stand-ins for the sources of the collection and for the connections to them."""

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from content_factory.collection.items import Item, PreviousCollection
from content_factory.collection.ports import Source, SourceError


def item(identifier: str, title: str = "a fox", **figures: int) -> Item:
    return Item(identifier, title, None, None, figures)


class FakeSource:
    """Gives `items`, or fails with `failure`."""

    attribution = "made up"

    def __init__(
        self,
        name: str,
        items: Sequence[Item] = (),
        *,
        shows_growth: bool = True,
        setting: str | None = None,
    ) -> None:
        self.name = name
        self.items = list(items)
        self.shows_growth = shows_growth
        self.setting = setting
        self.failure: Exception | None = None
        self.calls = 0

    def missing_setting(self) -> str | None:
        return self.setting

    def collect(
        self,
        previous: PreviousCollection | None,
        checkpoint: Callable[[], None],
    ) -> Sequence[Item]:
        self.calls += 1
        if self.failure:
            raise self.failure
        return self.items


class HangingSource(FakeSource):
    """Collects until it is stopped; `started` is made when it begins."""

    def __init__(self, name: str, started: Path) -> None:
        super().__init__(name)
        self._started = started

    def collect(
        self,
        previous: PreviousCollection | None,
        checkpoint: Callable[[], None],
    ) -> Sequence[Item]:
        self._started.touch()
        while True:
            checkpoint()
            time.sleep(0.05)


def served_sources(hanging: str | None) -> list[Source]:
    """For `serve_fake.py`: one that fails, then one that works, and one that
    hangs when `hanging` names the file that says it has started.
    """
    failing = FakeSource("failing")
    failing.failure = SourceError("made up to fail")
    working = FakeSource("working", [item("1", score=1)])
    more = [HangingSource("hanging", Path(hanging))] if hanging else []
    return [failing, working, *more]


class FakeFetch:
    """Answers by path; an exception among the answers is raised."""

    def __init__(self, answers: Mapping[str, bytes | Exception]) -> None:
        self.answers = dict(answers)
        self.asked: list[tuple[str, dict[str, str]]] = []

    def get(self, path: str, headers: Mapping[str, str] | None = None) -> bytes:
        self.asked.append((path, dict(headers or {})))
        answer = self.answers.get(path, b"null")
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def paths(self) -> list[str]:
        return [path for path, _ in self.asked]


class FakeConnection:
    """Stands for `HTTPSConnection`: every request gets the same answer."""

    def __init__(
        self,
        body: bytes = b"{}",
        status: int = 200,
        length: str | None = None,
    ) -> None:
        self.status = status
        self._body = body
        self._length = length
        self.requests: list[tuple[str, str, str, dict[str, str]]] = []
        self.host = ""
        self.timeout = 0.0

    def __call__(self, host: str, **options: Any) -> "FakeConnection":
        self.host, self.timeout = host, options["timeout"]
        return self

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        self.requests.append((self.host, method, path, headers))

    def getresponse(self) -> "FakeConnection":
        return self

    def getheader(self, name: str) -> str | None:
        return self._length

    def read(self, limit: int) -> bytes:
        return self._body[:limit]

    def close(self) -> None:
        pass
