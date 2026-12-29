"""What `GET /api/usage` says, and the changes of files the event stream sees."""

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pipeline_fakes import START
from test_api_app import web
from test_api_reads_and_writes import Api

from content_factory import ledger
from content_factory.agent_run import RECORDS_FILE
from content_factory.api.changes import Fingerprint
from content_factory.api.file_stamps import FileStamps
from content_factory.api.usage_files import UsageFiles
from content_factory.api.views import WorkerState
from content_factory.elevenlabs import BOUGHT
from content_factory.pipeline.journal import PLAN_WAIT_REASON
from content_factory.settings import Secret
from content_factory.storage.records import NewDecision, NewStepRun

# The clock is moved here: a month before it and one after it exist.
NOW = START + timedelta(days=45)  # 2030-02-15
MONTH_START = datetime.fromisoformat("2030-02-01T00:00:00+00:00")


@pytest.fixture
def api(database: Secret, tmp_path: Path) -> Api:
    api = Api(database, tmp_path)
    api.factory.clock.now = NOW
    return api


def usage(api: Api, limit: int | None = None) -> Any:
    with web(api, monthly_credits=limit) as client:
        response = client.get("/api/usage")
    assert response.status_code == 200
    return response.json()


def run_line(started_at: datetime = NOW, **changes: Any) -> str:
    record = {
        "started_at": started_at.isoformat(),
        "run": "private-slug",
        "role": "director",
        "attempt": 1,
        "model": "opus",
        "duration_seconds": 2.0,
        "usage": None,
        "model_usage": {"private": 1},
        "outcome": "success",
    }
    return json.dumps(record | changes) + "\n"


def write_runs(api: Api, *lines: str) -> None:
    (api.factory.data_dir / RECORDS_FILE).write_text("".join(lines), encoding="utf-8")


def ledger_file(api: Api) -> Path:
    folder = api.factory.data_dir / "voice"
    folder.mkdir(exist_ok=True)
    return folder / "usage.jsonl"


def entry(number: str, time: datetime, estimate: int) -> str:
    fields = {"id": number, "time": time.isoformat(), "estimate": estimate}
    return json.dumps(fields | {"key": f"private-key-{number}"}) + "\n"


def outcome(number: str, credits: int) -> str:
    return json.dumps({"id": number, "outcome": BOUGHT, "credits": credits}) + "\n"


def write_ledger(api: Api) -> Path:
    """A voice and a sound purchase, an unanswered request and last month's."""
    path = ledger_file(api)
    path.write_text(
        entry("voice", NOW, 100)
        + outcome("voice", 90)
        + entry("sound", MONTH_START, 40)
        + outcome("sound", 30)
        + entry("lost", NOW, 7)
        + entry("old", MONTH_START - timedelta(seconds=1), 1000),
        encoding="utf-8",
    )
    return path


def test_runs_of_the_month_newest_first(api: Api) -> None:
    second = timedelta(seconds=1)
    write_runs(
        api,
        run_line(MONTH_START, role="first"),
        run_line(MONTH_START - second, role="before"),
        run_line(NOW, role="last", outcome="timeout"),
        run_line(MONTH_START + timedelta(days=28), role="after"),
    )
    claude = usage(api)["claude"]
    assert [run["role"] for run in claude["records"]["runs"]] == ["last", "first"]
    totals = claude["records"]["totals"]
    assert (totals["runs"], totals["duration_seconds"]) == (2, 4.0)
    assert totals["outcomes"] == {"success": 1, "timeout": 1}


def test_list_is_cut_but_the_totals_are_not(api: Api) -> None:
    times = [MONTH_START + timedelta(minutes=each) for each in range(101)]
    write_runs(api, *map(run_line, times))
    records = usage(api)["claude"]["records"]
    assert len(records["runs"]) == 100
    assert records["runs"][-1]["started_at"] == "2030-02-01T00:01:00Z"
    assert records["totals"]["runs"] == 101


def test_tokens(api: Api) -> None:
    used = {
        "input_tokens": 1,
        "cache_creation_input_tokens": 20,
        "cache_read_input_tokens": 300,
        "output_tokens": 4,
    }
    write_runs(api, run_line(usage=used), run_line(MONTH_START))
    records = usage(api)["claude"]["records"]
    counted = [(run["input_tokens"], run["output_tokens"]) for run in records["runs"]]
    assert counted == [(321, 4), (None, None)]
    totals = records["totals"]
    assert (totals["input_tokens"], totals["output_tokens"]) == (321, 4)
    assert totals["runs_without_tokens"] == 1


def test_bad_lines_are_counted(api: Api) -> None:
    write_runs(
        api,
        run_line(),
        "not json\n",
        run_line(attempt="1"),
        run_line(outcome="unheard_of"),
        run_line(duration_seconds=float("nan")),
        '{"role": "director"}\n',
        run_line(),
        run_line()[:30],
    )
    records = usage(api)["claude"]["records"]
    assert (len(records["runs"]), records["skipped_lines"]) == (2, 6)


def test_plan_waits(api: Api) -> None:
    until = NOW + timedelta(hours=1)
    with api.factory.open_store() as store:
        waiting = store.step_runs.start(NewStepRun(step="vision", round=1))
        store.step_runs.mark_waiting(waiting.id, PLAN_WAIT_REASON, until)
        other = store.step_runs.start(NewStepRun(step="script", round=1))
        store.step_runs.mark_waiting(other.id, "something else", until)
        store.step_runs.start(NewStepRun(step="voice", round=1))
        store.decisions.open(NewDecision(kind="approval", subject="s", reason="r"))
    (wait,) = usage(api)["claude"]["waits"]
    assert wait["step"] == "vision"
    assert datetime.fromisoformat(wait["waits_until"]) == until


@pytest.mark.parametrize(
    ("limit", "left"), [(None, None), (500, 373), (0, 0), (100, 0)]
)
def test_credits_are_those_the_buyers_count(
    api: Api, limit: int | None, left: int | None
) -> None:
    path = write_ledger(api)
    credits = usage(api, limit)["elevenlabs"]
    assert credits == {"used": 127, "limit": limit, "left": left}
    assert ledger.Ledger(path).month_credits(NOW) == credits["used"]


def test_no_lock_is_taken(api: Api) -> None:
    write_ledger(api)
    with ledger.lock(api.factory.data_dir / "voice"):
        assert usage(api)["elevenlabs"]["used"] == 127


def test_nothing_recorded(api: Api) -> None:
    shown = usage(api)
    assert shown["month"] == "2030-02"
    assert shown["claude"]["records"]["runs"] == []
    assert shown["claude"]["records"]["skipped_lines"] == 0
    assert shown["claude"]["records"]["totals"]["runs"] == 0
    assert shown["elevenlabs"]["used"] == 0
    assert 0 < shown["disk"]["free_bytes"] <= shown["disk"]["total_bytes"]


@pytest.mark.parametrize("broken", ["ledger", "runs", "disk"])
def test_an_unreadable_part_leaves_the_others(
    api: Api, broken: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_runs(api, run_line())
    path = write_ledger(api)
    if broken == "ledger":
        with path.open("a", encoding="utf-8") as file:
            file.write("private nonsense\n")
    elif broken == "runs":
        # A folder cannot be read as a file.
        (api.factory.data_dir / RECORDS_FILE).unlink()
        (api.factory.data_dir / RECORDS_FILE).mkdir()
    else:

        def failing(path: object) -> None:
            raise OSError(f"cannot read {path}")

        monkeypatch.setattr(shutil, "disk_usage", failing)
    shown = usage(api, 500)
    unreadable = (
        shown["elevenlabs"]["used"] is None,
        shown["claude"]["records"] is None,
        shown["disk"] is None,
    )
    assert unreadable == (broken == "ledger", broken == "runs", broken == "disk")
    if broken == "ledger":
        assert shown["elevenlabs"] == {"used": None, "limit": 500, "left": None}
    assert_nothing_private(api, shown)


def assert_nothing_private(api: Api, shown: Any) -> None:
    text = json.dumps(shown)
    assert "private" not in text
    assert api.factory.data_dir.name not in text
    assert "model_usage" not in text


def test_nothing_private_is_shown(api: Api) -> None:
    write_runs(api, run_line())
    write_ledger(api)
    assert_nothing_private(api, usage(api))


def test_fingerprint_follows_the_files(api: Api) -> None:
    files = UsageFiles(api.factory.data_dir)
    read = Fingerprint(
        api.factory.open_store,
        lambda: WorkerState.RUNNING,
        FileStamps(files.records_file, files.ledger_file),
    )
    seen = [read()]
    assert read() == seen[0]
    ledger_file(api)
    for path in (files.records_file, files.ledger_file):
        for _ in ("created", "grown"):
            with path.open("a", encoding="utf-8") as file:
                file.write("line\n")
            current = read()
            assert current not in seen
            seen.append(current)
    assert read() == seen[-1]
