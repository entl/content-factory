"""Made-up data folders, database rows and stand-ins for the backup tests."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
from psycopg import sql

from content_factory.backup.database import (
    DatabaseState,
    TableSink,
    TableSource,
    Target,
)
from content_factory.settings import Secret

LEDGER = b'{"id": "a", "made": "up"}\n'
# What a backup of `made_data_folder` holds.
INCLUDED = {
    "memory/lessons/one.md": b"a made-up lesson\n",
    "designs/plain/DESIGN.md": b"# Made-up design",
    "designs/plain/kit/draw.js": b"draw()",
    "designs/plain/kit/.env.example": b"NAME=",
    "designs/plain/render.json": b"{}",
    "designs/plain/.import.json": b"{}",
    "designs/out/DESIGN.md": b"a design that is called out",
    "design-pictures/plain/stills/still-1.jpg": b"a made-up still",
    "design-pictures/plain/references/one.png": b"a made-up reference",
    "serials/fox/vision.md": b"a fox",
    "serials/fox/assets/fox.png": b"\x89PNG made up",
    "serials/fox/episodes/ep-01/run/state.json": b"{}",
    "serials/build/bible.md": b"a serial that is called build",
    "policy/content.md": b"be kind",
    "voices.json": b"[]",
    "voice/usage.jsonl": LEDGER,
}
# What it leaves out.
LEFT_OUT = {
    "designs/plain/kit/.env": b"TOKEN=made-up",
    "designs/plain/kit/.ENV.local": b"TOKEN=made-up",
    "designs/plain/kit/.npmrc": b"made up",
    "designs/plain/kit/server.PEM": b"made up",
    "designs/plain/kit/node_modules/lib/index.js": b"installed",
    "serials/fox/episodes/ep-01/out/episode.txt": b"generated",
    "serials/fox/episodes/ep-01/out/episode.mp4": b"video",
    "serials/fox/episodes/ep-01/public/voice.MP3": b"audio",
    "serials/fox/episodes/ep-01/public/sfx/beep.wav": b"audio",
    "serials/.fox.lock": b"",
    f"memory/.{'0' * 32}.tmp": b"half written",
    "voice/0123.json": b"a saved response",
    "voice/0123.mp3": b"audio",
    "voice/lock": b"",
    "sfx/beep.wav": b"audio",
    "collected/youtube/20300101T000000000000Z.json": b"{}",
    "pipeline.lock": b"",
    "agent-runs.jsonl": b"{}\n",
}


def write_files(root: Path, files: dict[str, bytes]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def made_data_folder(root: Path) -> Path:
    write_files(root, INCLUDED | LEFT_OUT)
    return root


def files_of(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# A row in every table of the numbered migrations and of the saver.
ROWS = r"""
INSERT INTO serials (channel_id, slug, design_id, status)
    VALUES ('c', 'fox', NULL, 'production');
INSERT INTO ideas (channel_id, slug, path, status, origin, serial_id)
    VALUES ('c', 'fox', E'memory/ideas/a\tb\\c\nd', 'started', 'owner', 1);
INSERT INTO episodes (channel_id, serial_id, number, status)
    VALUES ('c', 1, 1, 'approved');
INSERT INTO step_runs (channel_id, idea_id, step, round, status, result)
    VALUES ('c', 1, 'vision', 1, 'running', '{"a": "\n"}');
INSERT INTO design_entries (channel_id, design_id, status, brief)
    VALUES ('c', 'plain', 'proposed', '{"look": "made up"}');
INSERT INTO design_pictures (channel_id, entry_id, kind, file_name, position,
        source)
    VALUES ('c', 1, 'reference', 'one.png', 1, 'https://example.com/a');
INSERT INTO agent_runs (channel_id, step_run_id, started_at, role, attempt, model,
        duration_seconds, outcome)
    VALUES ('c', 1, now(), 'director', 1, 'm', 1.5, 'success');
INSERT INTO decisions (channel_id, kind, subject, reason, step_run_id)
    VALUES ('c', 'approval', 's', 'r', 1);
INSERT INTO usage (channel_id, provider, request_id, requested_at, key, estimate)
    VALUES ('c', 'p', 'r', now(), 'k', 5);
INSERT INTO publications (channel_id, episode_id, platform)
    VALUES ('c', 1, 'tiktok');
INSERT INTO telegram_messages (bot_id, chat_id, message_id, decision_id,
        has_buttons)
    VALUES ('1', 2, 3, 1, true);
INSERT INTO draft_attempts (channel_id, episode_id, started_at, state)
    VALUES ('c', 1, now(), 'sent');
INSERT INTO trend_analyses (channel_id, origin, status, instructions,
        requested_at, ended_at, read_until, decision_id)
    VALUES ('c', 'owner', 'failed', 'i', now(), now(), '{"s": "t"}', 1);
INSERT INTO design_jobs (channel_id, idea_slug, name, brief, step, status, round,
        set_round, fix_rounds, instructions, feedback, specification,
        approved_specification, comparison, requested_at)
    VALUES ('c', 'fox', 'fox', '{"a": "\n"}', 'kit', 'ready', 1, 1, 0, E'a\tb', '',
        '', '', '', now());
INSERT INTO design_ties (channel_id, serial_id, design_job_id, state, decision_id)
    VALUES ('c', 1, 1, 'waiting', 1);
INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint)
    VALUES ('t', '1', '{"v": 1}');
INSERT INTO checkpoint_blobs (thread_id, channel, version, type, blob)
    VALUES ('t', 'c', '1', 'bytes', '\x000a095c');
INSERT INTO checkpoint_writes (thread_id, checkpoint_id, task_id, idx, channel,
        blob)
    VALUES ('t', '1', 'k', 0, 'c', '\x00ff');
"""


def run_sql(address: Secret, statements: str) -> None:
    with psycopg.connect(address.get_secret_value(), autocommit=True) as database:
        database.execute(statements.encode())


def rows_of(address: Secret) -> dict[str, list[str]]:
    """Every row of every table, apart from the bookkeeping of the migrations."""
    with psycopg.connect(address.get_secret_value()) as database:
        database.execute("SET TIME ZONE 'UTC'")
        tables = database.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
            "AND tablename NOT LIKE '%migrations' ORDER BY tablename"
        ).fetchall()
        return {
            table: [
                row
                for (row,) in database.execute(
                    sql.SQL("SELECT to_jsonb(t)::text FROM {} t ORDER BY 1").format(
                        sql.Identifier(table)
                    )
                )
            ]
            for (table,) in tables
        }


class NoDatabase:
    """A `Database` with nothing in it, for tests of files and folders."""

    def copy_out(self, sink: TableSink) -> DatabaseState:
        return DatabaseState((), (), (), -1)

    def known_migrations(self) -> frozenset[int]:
        return frozenset()

    def known_saver_version(self) -> int:
        return -1

    def inspect(self) -> Target:
        return Target(is_foreign=False, has_rows=False)

    def restore(self, state: DatabaseState, source: TableSource) -> None:
        pass


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2030, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        # Each reading differs, so that two backups never have one name.
        self.now += timedelta(microseconds=1)
        return self.now

    def advance(self, **span: float) -> None:
        self.now += timedelta(**span)


@contextmanager
def changed_byte(path: Path, entry: bytes) -> Iterator[None]:
    """Damage the stored data of the entry whose name is `entry`."""
    original = path.read_bytes()
    damaged = bytearray(original)
    damaged[original.index(entry) + len(entry) + 25] ^= 0xFF
    path.write_bytes(bytes(damaged))
    yield
    path.write_bytes(original)
