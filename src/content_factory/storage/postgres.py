"""The store on Postgres, through psycopg 3."""

import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, LiteralString

import psycopg
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import class_row, dict_row
from psycopg.types.json import Jsonb

from content_factory.errors import StorageError, UnstorableValue
from content_factory.settings import Secret
from content_factory.storage import migrator
from content_factory.storage.records import (
    DEFAULT_CHANNEL,
    AgentRun,
    Analysis,
    AnalysisOrigin,
    Answer,
    AnswerResult,
    BotChat,
    Decision,
    DesignEntry,
    DesignJob,
    DesignPicture,
    DesignTie,
    DraftAttempt,
    DraftAttemptState,
    Episode,
    EpisodeStatus,
    Idea,
    IdeaStatus,
    NewAgentRun,
    NewDecision,
    NewDesignEntry,
    NewDesignJob,
    NewDesignPicture,
    NewDesignTie,
    NewDraftAttempt,
    NewEpisode,
    NewIdea,
    NewPublication,
    NewSerial,
    NewStepRun,
    NewTelegramMessage,
    NewUsage,
    Publication,
    Serial,
    SerialStatus,
    StepResult,
    StepRun,
    TelegramMessage,
    Usage,
    UsageOutcome,
    WaitingSerial,
)
from content_factory.storage.repositories import Store

_CONNECT_SECONDS = 10
# Any numbers nothing else in this database locks.
_SERIAL_STARTS_LOCK = 4_021_000_002
_LIBRARY_LOCK = 4_021_000_004
_SAVER_SETUP_LOCK = 4_021_000_003
# The calendar month of requested_at; the connection's time zone is UTC.
_THIS_MONTH: LiteralString = (
    "requested_at >= date_trunc('month', statement_timestamp()) "
    "AND requested_at < date_trunc('month', statement_timestamp()) "
    "+ interval '1 month'"
)
_NOT_MIGRATED = "the database is not migrated; run `uv run content-factory migrate`"

_Connection = psycopg.Connection[Any]
_Params = Mapping[str, object]


def storage_error(error: psycopg.Error) -> StorageError:
    # Only the server's one-line summary: libpq's own messages name the address.
    summary = error.diag.message_primary or "the connection was lost"
    kind = UnstorableValue if isinstance(error, psycopg.DataError) else StorageError
    return kind(f"database error: {summary}")


def connect(address: Secret) -> _Connection:
    """Connect within `_CONNECT_SECONDS`, whatever the address resolves to.

    psycopg's own timeout applies to each resolved address separately, so the
    whole attempt is bounded here.
    """
    result: Future[_Connection] = Future()

    def attempt() -> None:
        try:
            result.set_result(
                psycopg.connect(
                    address.get_secret_value(),
                    autocommit=True,
                    connect_timeout=_CONNECT_SECONDS,
                )
            )
        except (psycopg.Error, ValueError, OSError) as error:
            result.set_exception(error)

    threading.Thread(target=attempt, daemon=True).start()
    try:
        return result.result(timeout=_CONNECT_SECONDS)
    except (psycopg.Error, ValueError, OSError):  # OSError: also the timeout
        # Without the cause, which may hold the address and the password.
        raise StorageError(
            "cannot connect: DATABASE_URL cannot be used or the database server "
            "cannot be reached"
        ) from None


@contextmanager
def _transaction(address: Secret) -> Iterator[_Connection]:
    """A connection whose work commits on normal exit and rolls back otherwise."""
    connection = connect(address)
    try:
        connection.isolation_level = psycopg.IsolationLevel.READ_COMMITTED
        connection.execute("SET TIME ZONE 'UTC'")
        with connection.transaction():
            yield connection
    except psycopg.Error as error:
        raise storage_error(error) from None
    finally:
        connection.close()


class _Table:
    def __init__(self, connection: _Connection) -> None:
        self._connection = connection

    def _fetch[Record](
        self, record: type[Record], query: LiteralString, params: _Params
    ) -> list[Record]:
        try:
            # A savepoint: a refused statement leaves the store usable, and the
            # caller's earlier changes are still committed.
            with (
                self._connection.transaction(),
                self._connection.cursor(row_factory=class_row(record)) as cursor,
            ):
                return cursor.execute(query, params).fetchall()
        except psycopg.Error as error:
            raise storage_error(error) from None

    def _run(self, query: LiteralString, params: _Params) -> None:
        """A statement whose result nobody reads."""
        try:
            with self._connection.transaction():
                self._connection.execute(query, params)
        except psycopg.Error as error:
            raise storage_error(error) from None

    def _first[Record](
        self, record: type[Record], query: LiteralString, params: _Params
    ) -> Record | None:
        return next(iter(self._fetch(record, query, params)), None)

    def _one[Record](
        self,
        record: type[Record],
        query: LiteralString,
        params: _Params,
        missing: str = "the database returned no row",
    ) -> Record:
        found = self._first(record, query, params)
        if found is None:
            raise StorageError(missing)
        return found


class _Serials(_Table):
    def add(self, serial: NewSerial) -> Serial:
        return self._one(
            Serial,
            "INSERT INTO serials (channel_id, slug, design_id, status) "
            "VALUES (%(channel_id)s, %(slug)s, %(design_id)s, %(status)s) RETURNING *",
            vars(serial),
        )

    def lock_starts(self) -> None:
        # Released by the database at commit or rollback.
        self._run("SELECT pg_advisory_xact_lock(%(key)s)", {"key": _SERIAL_STARTS_LOCK})

    def get_by_slug(self, slug: str) -> Serial | None:
        return self._first(
            Serial, "SELECT * FROM serials WHERE slug = %(slug)s", {"slug": slug}
        )

    def get_by_id(self, serial_id: int) -> Serial | None:
        return self._first(
            Serial, "SELECT * FROM serials WHERE id = %(id)s", {"id": serial_id}
        )

    def list_all(self) -> list[Serial]:
        return self._fetch(Serial, "SELECT * FROM serials ORDER BY id", {})

    def change_status(self, serial_id: int, status: SerialStatus) -> Serial:
        return self._one(
            Serial,
            "UPDATE serials SET status = %(status)s, "
            "updated_at = statement_timestamp() WHERE id = %(id)s RETURNING *",
            {"id": serial_id, "status": status},
            f"there is no serial {serial_id}",
        )

    def set_design(self, serial_id: int, design_id: str) -> Serial:
        return self._one(
            Serial,
            "UPDATE serials SET design_id = %(design_id)s, "
            "updated_at = statement_timestamp() WHERE id = %(id)s RETURNING *",
            {"id": serial_id, "design_id": design_id},
            f"there is no serial {serial_id}",
        )


class _Ideas(_Table):
    def add(self, idea: NewIdea) -> Idea:
        return self._one(
            Idea,
            "INSERT INTO ideas (channel_id, slug, path, status, origin) "
            "VALUES (%(channel_id)s, %(slug)s, %(path)s, %(status)s, %(origin)s) "
            "RETURNING *",
            vars(idea),
        )

    def get(self, idea_id: int) -> Idea | None:
        return self._first(
            Idea, "SELECT * FROM ideas WHERE id = %(id)s", {"id": idea_id}
        )

    def get_by_slug(self, slug: str) -> Idea | None:
        return self._first(
            Idea, "SELECT * FROM ideas WHERE slug = %(slug)s", {"slug": slug}
        )

    def list_all(self) -> list[Idea]:
        return self._fetch(Idea, "SELECT * FROM ideas ORDER BY id", {})

    def link_serial(self, idea_id: int, serial_id: int) -> Idea:
        return self._one(
            Idea,
            "UPDATE ideas SET serial_id = %(serial_id)s, status = 'started', "
            "updated_at = statement_timestamp() WHERE id = %(id)s RETURNING *",
            {"id": idea_id, "serial_id": serial_id},
            f"there is no idea {idea_id}",
        )

    def change_status(self, idea_id: int, status: IdeaStatus) -> Idea:
        return self._one(
            Idea,
            "UPDATE ideas SET status = %(status)s, "
            "updated_at = statement_timestamp() WHERE id = %(id)s RETURNING *",
            {"id": idea_id, "status": status},
            f"there is no idea {idea_id}",
        )


class _Episodes(_Table):
    def add(self, episode: NewEpisode) -> Episode:
        return self._one(
            Episode,
            "INSERT INTO episodes (channel_id, serial_id, number, status) "
            "VALUES (%(channel_id)s, %(serial_id)s, %(number)s, %(status)s) "
            "RETURNING *",
            vars(episode),
        )

    def get(self, serial_id: int, number: int) -> Episode | None:
        return self._first(
            Episode,
            "SELECT * FROM episodes "
            "WHERE serial_id = %(serial_id)s AND number = %(number)s",
            {"serial_id": serial_id, "number": number},
        )

    def get_by_id(self, episode_id: int) -> Episode | None:
        return self._first(
            Episode, "SELECT * FROM episodes WHERE id = %(id)s", {"id": episode_id}
        )

    def list_for_serial(self, serial_id: int) -> list[Episode]:
        return self._fetch(
            Episode,
            "SELECT * FROM episodes WHERE serial_id = %(serial_id)s ORDER BY number",
            {"serial_id": serial_id},
        )

    def list_all(self) -> list[Episode]:
        return self._fetch(
            Episode, "SELECT * FROM episodes ORDER BY serial_id, number", {}
        )

    def change_status(
        self, episode_id: int, status: EpisodeStatus, at: datetime | None = None
    ) -> Episode:
        return self._one(
            Episode,
            "UPDATE episodes SET status = %(status)s, "
            "updated_at = coalesce(%(at)s, statement_timestamp()) "
            "WHERE id = %(id)s RETURNING *",
            {"id": episode_id, "status": status, "at": at},
            f"there is no episode {episode_id}",
        )


@dataclass(frozen=True)
class _Until:
    until: datetime | None


class _StepRuns(_Table):
    def start(self, run: NewStepRun) -> StepRun:
        return self._one(
            StepRun,
            "INSERT INTO step_runs "
            "(channel_id, serial_id, episode_id, idea_id, step, round, status) "
            "VALUES (%(channel_id)s, %(serial_id)s, %(episode_id)s, %(idea_id)s, "
            "%(step)s, %(round)s, 'running') RETURNING *",
            vars(run),
        )

    def find(self, run: NewStepRun) -> StepRun | None:
        return self._first(
            StepRun,
            "SELECT * FROM step_runs WHERE step = %(step)s AND round = %(round)s "
            "AND idea_id IS NOT DISTINCT FROM %(idea_id)s "
            "AND serial_id IS NOT DISTINCT FROM %(serial_id)s "
            "AND episode_id IS NOT DISTINCT FROM %(episode_id)s",
            vars(run),
        )

    def mark_waiting(
        self, step_run_id: int, reason: str, until: datetime | None = None
    ) -> StepRun:
        return self._change(
            step_run_id,
            "UPDATE step_runs SET status = 'waiting', waiting_reason = %(reason)s, "
            "waits_until = %(until)s WHERE id = %(id)s "
            "AND finished_at IS NULL RETURNING *",
            {"reason": reason, "until": until},
        )

    def resume(self, step_run_id: int) -> StepRun:
        return self._change(
            step_run_id,
            "UPDATE step_runs SET status = 'running', waiting_reason = NULL "
            "WHERE id = %(id)s AND finished_at IS NULL RETURNING *",
            {},
        )

    def finish(
        self, step_run_id: int, status: StepResult, result: object = None
    ) -> StepRun:
        return self._change(
            step_run_id,
            "UPDATE step_runs SET status = %(status)s, result = %(result)s, "
            "waiting_reason = NULL, finished_at = statement_timestamp() "
            "WHERE id = %(id)s AND finished_at IS NULL RETURNING *",
            {"status": status, "result": _json(result)},
        )

    def _change(
        self, step_run_id: int, query: LiteralString, params: _Params
    ) -> StepRun:
        return self._one(
            StepRun,
            query,
            {"id": step_run_id, **params},
            f"there is no step run {step_run_id} that is not finished",
        )

    def latest_wait(self) -> datetime | None:
        return self._one(
            _Until, "SELECT max(waits_until) AS until FROM step_runs", {}
        ).until

    def list_for_serial(self, serial_id: int) -> list[StepRun]:
        return self._fetch(
            StepRun,
            "SELECT * FROM step_runs WHERE serial_id = %(serial_id)s ORDER BY id",
            {"serial_id": serial_id},
        )

    def list_for_episode(self, episode_id: int) -> list[StepRun]:
        return self._fetch(
            StepRun,
            "SELECT * FROM step_runs WHERE episode_id = %(episode_id)s ORDER BY id",
            {"episode_id": episode_id},
        )

    def list_all(self) -> list[StepRun]:
        return self._fetch(StepRun, "SELECT * FROM step_runs ORDER BY id", {})

    def list_unfinished(self) -> list[StepRun]:
        return self._fetch(
            StepRun,
            "SELECT * FROM step_runs WHERE status IN ('running', 'waiting') "
            "ORDER BY id",
            {},
        )


def _json(value: Any) -> Jsonb | None:
    # None stays SQL NULL instead of becoming the JSON value null.
    return None if value is None else Jsonb(value)


class _AgentRuns(_Table):
    def add(self, run: NewAgentRun) -> AgentRun:
        return self._one(
            AgentRun,
            "INSERT INTO agent_runs (channel_id, step_run_id, started_at, role, "
            "attempt, model, duration_seconds, usage, model_usage, outcome) "
            "VALUES (%(channel_id)s, %(step_run_id)s, %(started_at)s, %(role)s, "
            "%(attempt)s, %(model)s, %(duration_seconds)s, %(usage)s, "
            "%(model_usage)s, %(outcome)s) RETURNING *",
            vars(run)
            | {"usage": _json(run.usage), "model_usage": _json(run.model_usage)},
        )

    def list_for_step_run(self, step_run_id: int) -> list[AgentRun]:
        return self._fetch(
            AgentRun,
            "SELECT * FROM agent_runs WHERE step_run_id = %(step_run_id)s ORDER BY id",
            {"step_run_id": step_run_id},
        )


class _Decisions(_Table):
    def open(self, decision: NewDecision) -> Decision:
        return self._one(
            Decision,
            "INSERT INTO decisions "
            "(channel_id, serial_id, episode_id, step_run_id, kind, subject, reason, "
            "material) VALUES (%(channel_id)s, %(serial_id)s, %(episode_id)s, "
            "%(step_run_id)s, %(kind)s, %(subject)s, %(reason)s, %(material)s) "
            "RETURNING *",
            vars(decision),
        )

    def get(self, decision_id: int) -> Decision | None:
        return self._first(
            Decision,
            "SELECT * FROM decisions WHERE id = %(id)s",
            {"id": decision_id},
        )

    def get_for_step_run(self, step_run_id: int) -> Decision | None:
        return self._first(
            Decision,
            "SELECT * FROM decisions WHERE step_run_id = %(step_run_id)s",
            {"step_run_id": step_run_id},
        )

    def list_open(self) -> list[Decision]:
        return self._fetch(
            Decision, "SELECT * FROM decisions WHERE answer IS NULL ORDER BY id", {}
        )

    def list_open_for_serial(self, serial_id: int) -> list[Decision]:
        return self._fetch(
            Decision,
            "SELECT * FROM decisions "
            "WHERE answer IS NULL AND serial_id = %(serial_id)s ORDER BY id",
            {"serial_id": serial_id},
        )

    def answer(self, decision_id: int, answer: Answer) -> AnswerResult:
        # A second answer waits for the first one's row lock, then matches no row.
        recorded = self._first(
            Decision,
            "UPDATE decisions SET answer = %(answer)s, "
            "instructions = %(instructions)s, answered_via = %(answered_via)s, "
            "choice = %(choice)s, "
            "answered_at = statement_timestamp() "
            "WHERE id = %(id)s AND answer IS NULL RETURNING *",
            vars(answer) | {"id": decision_id},
        )
        if recorded is not None:
            return AnswerResult(recorded, recorded=True)
        stored = self.get(decision_id)
        if stored is None:
            raise StorageError(f"there is no decision {decision_id}")
        return AnswerResult(stored, recorded=False)

    def list_due(self, age: timedelta) -> list[Decision]:
        return self._fetch(
            Decision,
            "SELECT * FROM decisions WHERE answer IS NULL "
            "AND (asked_at IS NULL OR asked_at <= statement_timestamp() - %(age)s) "
            "ORDER BY id",
            {"age": age},
        )

    def mark_asked(self, decision_id: int) -> Decision:
        return self._one(
            Decision,
            "UPDATE decisions SET asked_at = statement_timestamp() "
            "WHERE id = %(id)s RETURNING *",
            {"id": decision_id},
            f"there is no decision {decision_id}",
        )


@dataclass(frozen=True)
class _Total:
    credits: int


class _Usage(_Table):
    def record(self, usage: NewUsage) -> Usage:
        return self._one(
            Usage,
            "INSERT INTO usage "
            "(channel_id, provider, request_id, requested_at, key, estimate) "
            "VALUES (%(channel_id)s, %(provider)s, %(request_id)s, "
            "%(requested_at)s, %(key)s, %(estimate)s) RETURNING *",
            vars(usage),
        )

    def find(self, provider: str, request_id: str) -> Usage | None:
        return self._first(
            Usage,
            "SELECT * FROM usage "
            "WHERE provider = %(provider)s AND request_id = %(request_id)s",
            {"provider": provider, "request_id": request_id},
        )

    def record_outcome(
        self, provider: str, request_id: str, outcome: UsageOutcome, credits: int
    ) -> Usage:
        return self._one(
            Usage,
            "UPDATE usage SET outcome = %(outcome)s, credits = %(credits)s "
            "WHERE provider = %(provider)s AND request_id = %(request_id)s "
            "AND outcome IS NULL RETURNING *",
            {
                "provider": provider,
                "request_id": request_id,
                "outcome": outcome,
                "credits": credits,
            },
            f"there is no {provider} request {request_id} without an outcome",
        )

    def month_credits(self, provider: str) -> int:
        return self._one(
            _Total,
            "SELECT coalesce(sum(coalesce(credits, estimate)), 0)::bigint AS credits "
            "FROM usage WHERE provider = %(provider)s AND " + _THIS_MONTH,
            {"provider": provider},
        ).credits

    def list_month(self) -> list[Usage]:
        return self._fetch(
            Usage,
            "SELECT * FROM usage WHERE "
            + _THIS_MONTH
            + " ORDER BY requested_at DESC, id DESC",
            {},
        )


class _Publications(_Table):
    def record_draft(self, publication: NewPublication) -> Publication:
        return self._one(
            Publication,
            "INSERT INTO publications "
            "(channel_id, episode_id, platform, postiz_post_id, draft_sent_at) "
            "VALUES (%(channel_id)s, %(episode_id)s, %(platform)s, "
            "%(postiz_post_id)s, "
            "coalesce(%(draft_sent_at)s, statement_timestamp())) RETURNING *",
            vars(publication),
        )

    def confirm_published(self, publication_id: int) -> Publication:
        # Confirming again keeps the first time.
        return self._one(
            Publication,
            "UPDATE publications "
            "SET published_at = coalesce(published_at, statement_timestamp()) "
            "WHERE id = %(id)s RETURNING *",
            {"id": publication_id},
            f"there is no publication {publication_id}",
        )

    def get(self, publication_id: int) -> Publication | None:
        return self._first(
            Publication,
            "SELECT * FROM publications WHERE id = %(id)s",
            {"id": publication_id},
        )

    def get_for_episode(self, episode_id: int) -> list[Publication]:
        return self._fetch(
            Publication,
            "SELECT * FROM publications WHERE episode_id = %(episode_id)s ORDER BY id",
            {"episode_id": episode_id},
        )

    def list_unpublished(self) -> list[Publication]:
        return self._fetch(
            Publication,
            "SELECT * FROM publications WHERE published_at IS NULL ORDER BY id",
            {},
        )

    def list_all(self) -> list[Publication]:
        return self._fetch(Publication, "SELECT * FROM publications ORDER BY id", {})


class _DraftAttempts(_Table):
    def start(self, attempt: NewDraftAttempt) -> DraftAttempt:
        return self._one(
            DraftAttempt,
            "INSERT INTO draft_attempts (channel_id, episode_id, started_at, state) "
            "VALUES (%(channel_id)s, %(episode_id)s, %(started_at)s, 'started') "
            "RETURNING *",
            vars(attempt),
        )

    def record_post_id(self, attempt_id: int, post_id: str) -> DraftAttempt:
        return self._change(
            attempt_id,
            "UPDATE draft_attempts SET postiz_post_id = %(post_id)s "
            "WHERE id = %(id)s RETURNING *",
            {"post_id": post_id},
        )

    def settle(self, attempt_id: int, state: DraftAttemptState) -> DraftAttempt:
        return self._change(
            attempt_id,
            "UPDATE draft_attempts SET state = %(state)s WHERE id = %(id)s RETURNING *",
            {"state": state},
        )

    def latest(self, episode_id: int) -> DraftAttempt | None:
        return self._first(
            DraftAttempt,
            "SELECT * FROM draft_attempts WHERE episode_id = %(episode_id)s "
            "ORDER BY id DESC LIMIT 1",
            {"episode_id": episode_id},
        )

    def list_possible(self) -> list[DraftAttempt]:
        return self._fetch(
            DraftAttempt,
            "SELECT * FROM draft_attempts WHERE state <> 'refused' ORDER BY id",
            {},
        )

    def _change(
        self, attempt_id: int, query: LiteralString, params: _Params
    ) -> DraftAttempt:
        return self._one(
            DraftAttempt,
            query,
            {"id": attempt_id, **params},
            f"there is no draft attempt {attempt_id}",
        )


@dataclass(frozen=True)
class _PublicationId:
    publication_id: int


@dataclass(frozen=True)
class _DesignTieId:
    design_tie_id: int


class _TelegramMessages(_Table):
    def record(self, message: NewTelegramMessage) -> TelegramMessage:
        return self._one(
            TelegramMessage,
            "INSERT INTO telegram_messages (bot_id, chat_id, message_id, "
            "decision_id, publication_id, design_tie_id, has_buttons) "
            "VALUES (%(bot_id)s, %(chat_id)s, %(message_id)s, %(decision_id)s, "
            "%(publication_id)s, %(design_tie_id)s, %(has_buttons)s) RETURNING *",
            vars(message),
        )

    def find(self, chat: BotChat, message_id: int) -> TelegramMessage | None:
        return self._first(
            TelegramMessage,
            "SELECT * FROM telegram_messages WHERE bot_id = %(bot_id)s "
            "AND chat_id = %(chat_id)s AND message_id = %(message_id)s",
            vars(chat) | {"message_id": message_id},
        )

    def list_decisions_to_send(self, chat: BotChat, age: timedelta) -> list[Decision]:
        return self._fetch(
            Decision,
            "SELECT * FROM decisions d WHERE d.answer IS NULL AND NOT EXISTS ("
            "SELECT 1 FROM telegram_messages m WHERE m.decision_id = d.id "
            "AND m.bot_id = %(bot_id)s AND m.chat_id = %(chat_id)s "
            "AND m.has_buttons AND m.sent_at > statement_timestamp() - %(age)s) "
            "ORDER BY d.id",
            vars(chat) | {"age": age},
        )

    def publications_with_buttons(self, chat: BotChat) -> set[int]:
        rows = self._fetch(
            _PublicationId,
            "SELECT publication_id FROM telegram_messages "
            "WHERE bot_id = %(bot_id)s AND chat_id = %(chat_id)s "
            "AND has_buttons AND publication_id IS NOT NULL",
            vars(chat),
        )
        return {row.publication_id for row in rows}

    def told_waits(self, chat: BotChat) -> set[int]:
        rows = self._fetch(
            _DesignTieId,
            "SELECT design_tie_id FROM telegram_messages "
            "WHERE bot_id = %(bot_id)s AND chat_id = %(chat_id)s "
            "AND design_tie_id IS NOT NULL",
            vars(chat),
        )
        return {row.design_tie_id for row in rows}

    def list_outdated(self, chat: BotChat) -> list[TelegramMessage]:
        return self._fetch(
            TelegramMessage,
            "SELECT m.* FROM telegram_messages m "
            "LEFT JOIN decisions d ON d.id = m.decision_id "
            "LEFT JOIN publications p ON p.id = m.publication_id "
            "WHERE m.bot_id = %(bot_id)s AND m.chat_id = %(chat_id)s "
            "AND m.has_buttons AND m.settled_at IS NULL "
            "AND (d.answer IS NOT NULL OR p.published_at IS NOT NULL) "
            "ORDER BY m.id",
            vars(chat),
        )

    def mark_settled(self, telegram_message_id: int) -> None:
        self._run(
            "UPDATE telegram_messages SET settled_at = statement_timestamp() "
            "WHERE id = %(id)s",
            {"id": telegram_message_id},
        )


@dataclass(frozen=True)
class _ReadUntil:
    read_until: dict[str, str]


@dataclass(frozen=True)
class _AnalysisId:
    id: int
    decision_id: int


@dataclass(frozen=True)
class _Slug:
    slug: str


class _Analyses(_Table):
    def request(
        self, origin: AnalysisOrigin, instructions: str, at: datetime
    ) -> Analysis | None:
        return self._first(
            Analysis,
            "INSERT INTO trend_analyses "
            "(channel_id, origin, status, instructions, requested_at) "
            "VALUES (%(channel_id)s, %(origin)s, 'requested', %(instructions)s, "
            "%(at)s) "
            "ON CONFLICT (channel_id) WHERE ended_at IS NULL DO NOTHING RETURNING *",
            {
                "channel_id": DEFAULT_CHANNEL,
                "origin": origin,
                "instructions": instructions,
                "at": at,
            },
        )

    def unfinished(self) -> Analysis | None:
        return self._first(
            Analysis, "SELECT * FROM trend_analyses WHERE ended_at IS NULL", {}
        )

    def start(self, analysis_id: int) -> None:
        self._run(
            "UPDATE trend_analyses SET status = 'running' WHERE id = %(id)s",
            {"id": analysis_id},
        )

    def wait(self, analysis_id: int, until: datetime) -> None:
        self._run(
            "UPDATE trend_analyses SET status = 'waiting', waits_until = %(until)s "
            "WHERE id = %(id)s",
            {"id": analysis_id, "until": until},
        )

    def accept(
        self, analysis_id: int, result: object, read_until: Mapping[str, datetime]
    ) -> Analysis:
        times = {source: time.isoformat() for source, time in read_until.items()}
        return self._one(
            Analysis,
            "UPDATE trend_analyses SET result = %(result)s, "
            "read_until = %(read_until)s WHERE id = %(id)s RETURNING *",
            {"id": analysis_id, "result": Jsonb(result), "read_until": Jsonb(times)},
            f"there is no analysis {analysis_id}",
        )

    def keep_changes(
        self,
        analysis_id: int,
        changes: Sequence[Mapping[str, object]],
        ideas: Sequence[Mapping[str, object]],
        designs: Sequence[Mapping[str, object]],
    ) -> None:
        self._run(
            "UPDATE trend_analyses SET changes = %(changes)s, ideas = %(ideas)s, "
            "designs = %(designs)s WHERE id = %(id)s",
            {
                "id": analysis_id,
                "changes": Jsonb(changes),
                "ideas": Jsonb(ideas),
                "designs": Jsonb(designs),
            },
        )

    def kept_idea_slugs(self) -> set[str]:
        rows = self._fetch(
            _Slug,
            "SELECT kept->>'slug' AS slug "
            "FROM trend_analyses, jsonb_array_elements(ideas) AS kept",
            {},
        )
        return {row.slug for row in rows}

    def succeed(self, analysis_id: int, at: datetime) -> None:
        self._run(
            "UPDATE trend_analyses SET status = 'succeeded', ended_at = %(at)s "
            "WHERE id = %(id)s",
            {"id": analysis_id, "at": at},
        )

    def fail(
        self, analysis_id: int, at: datetime, reason: str, decision_id: int | None
    ) -> None:
        self._run(
            "UPDATE trend_analyses SET status = 'failed', ended_at = %(at)s, "
            "failure_reason = %(reason)s, decision_id = %(decision_id)s "
            "WHERE id = %(id)s",
            {
                "id": analysis_id,
                "at": at,
                "reason": reason,
                "decision_id": decision_id,
            },
        )

    def discard_scheduled(self) -> None:
        self._run(
            "DELETE FROM trend_analyses WHERE ended_at IS NULL "
            "AND origin = 'schedule' AND result IS NULL",
            {},
        )

    def last_ended(self) -> datetime | None:
        return self._one(
            _Until, "SELECT max(ended_at) AS until FROM trend_analyses", {}
        ).until

    def latest_ended(self) -> Analysis | None:
        return self._first(
            Analysis,
            "SELECT * FROM trend_analyses WHERE ended_at IS NOT NULL "
            "ORDER BY ended_at DESC, id DESC LIMIT 1",
            {},
        )

    def last_read(self) -> dict[str, datetime]:
        found = self._first(
            _ReadUntil,
            "SELECT read_until FROM trend_analyses WHERE status = 'succeeded' "
            "ORDER BY id DESC LIMIT 1",
            {},
        )
        if found is None:
            return {}
        return {
            source: datetime.fromisoformat(time)
            for source, time in found.read_until.items()
        }

    def latest_wait(self) -> datetime | None:
        return self._one(
            _Until, "SELECT max(waits_until) AS until FROM trend_analyses", {}
        ).until

    def has_open_question(self) -> bool:
        return bool(
            self._fetch(
                _AnalysisId,
                "SELECT a.id, a.decision_id FROM trend_analyses a "
                "JOIN decisions d ON d.id = a.decision_id WHERE d.answer IS NULL",
                {},
            )
        )

    def next_answered(self) -> tuple[int, Decision] | None:
        # Locked: a second worker could not act on the same answer.
        found = self._first(
            _AnalysisId,
            "SELECT a.id, a.decision_id FROM trend_analyses a "
            "JOIN decisions d ON d.id = a.decision_id "
            "WHERE d.answer IS NOT NULL AND a.answered_at IS NULL "
            "ORDER BY a.id LIMIT 1 FOR UPDATE OF a",
            {},
        )
        if found is None:
            return None
        decision = self._one(
            Decision,
            "SELECT * FROM decisions WHERE id = %(id)s",
            {"id": found.decision_id},
        )
        return found.id, decision

    def mark_answered(self, analysis_id: int, at: datetime) -> None:
        self._run(
            "UPDATE trend_analyses SET answered_at = %(at)s WHERE id = %(id)s",
            {"id": analysis_id, "at": at},
        )


class _DesignJobs(_Table):
    def request(self, job: NewDesignJob) -> DesignJob | None:
        return self._first(
            DesignJob,
            "INSERT INTO design_jobs (channel_id, idea_slug, design_id, name, brief, "
            "requested_at, step, status, round, set_round, fix_rounds, "
            "instructions, feedback, specification, approved_specification, "
            "comparison) "
            "VALUES (%(channel_id)s, %(idea_slug)s, %(design_id)s, %(name)s, %(brief)s, "
            "%(requested_at)s, 'specification', 'ready', 1, 1, 0, '', '', '', '', '') "
            "ON CONFLICT DO NOTHING RETURNING *",
            {**vars(job), "brief": Jsonb(job.brief)},
        )

    def get(self, job_id: int) -> DesignJob | None:
        return self._first(
            DesignJob, "SELECT * FROM design_jobs WHERE id = %(id)s", {"id": job_id}
        )

    def latest(self, idea_slug: str) -> DesignJob | None:
        return self._first(
            DesignJob,
            "SELECT * FROM design_jobs WHERE idea_slug = %(idea_slug)s "
            "ORDER BY id DESC LIMIT 1",
            {"idea_slug": idea_slug},
        )

    def open_for_design(self, design_id: str) -> DesignJob | None:
        return self._first(
            DesignJob,
            "SELECT * FROM design_jobs WHERE design_id = %(design_id)s "
            "AND status NOT IN ('approved', 'rejected')",
            {"design_id": design_id},
        )

    def list_all(self) -> list[DesignJob]:
        return self._fetch(DesignJob, "SELECT * FROM design_jobs ORDER BY id", {})

    def save(self, job: DesignJob) -> None:
        self._run(
            "UPDATE design_jobs SET name = %(name)s, step = %(step)s, "
            "status = %(status)s, round = %(round)s, set_round = %(set_round)s, "
            "fix_rounds = %(fix_rounds)s, instructions = %(instructions)s, "
            "feedback = %(feedback)s, specification = %(specification)s, "
            "approved_specification = %(approved_specification)s, "
            "comparison = %(comparison)s, question = %(question)s, "
            "decision_id = %(decision_id)s, waits_until = %(waits_until)s, "
            "ended_at = %(ended_at)s WHERE id = %(id)s",
            vars(job),
        )

    def latest_wait(self) -> datetime | None:
        return self._one(
            _Until, "SELECT max(waits_until) AS until FROM design_jobs", {}
        ).until


class _DesignTies(_Table):
    def add(self, tie: NewDesignTie) -> DesignTie:
        return self._one(
            DesignTie,
            "INSERT INTO design_ties "
            "(channel_id, serial_id, design_job_id, design_id, state) VALUES "
            "(%(channel_id)s, %(serial_id)s, %(design_job_id)s, %(design_id)s, 'tied') "
            "RETURNING *",
            vars(tie),
        )

    def get(self, serial_id: int) -> DesignTie | None:
        return self._first(
            DesignTie,
            "SELECT * FROM design_ties WHERE serial_id = %(serial_id)s",
            {"serial_id": serial_id},
        )

    def save(self, tie: DesignTie) -> None:
        self._run(
            "UPDATE design_ties SET state = %(state)s, "
            "design_job_id = %(design_job_id)s, design_id = %(design_id)s, "
            "decision_id = %(decision_id)s WHERE id = %(id)s",
            vars(tie),
        )

    def list_waiting(self) -> list[WaitingSerial]:
        return self._fetch(
            WaitingSerial,
            "SELECT t.id AS tie_id, s.id AS serial_id, s.slug AS serial_slug, "
            "j.name AS design_name, j.status AS job_status FROM design_ties t "
            "JOIN serials s ON s.id = t.serial_id "
            "JOIN design_jobs j ON j.id = t.design_job_id "
            "WHERE t.state = 'waiting' ORDER BY t.id",
            {},
        )


class _DesignLibrary(_Table):
    def add(self, entry: NewDesignEntry) -> DesignEntry:
        return self._one(
            DesignEntry,
            "INSERT INTO design_entries (channel_id, design_id, name, description, "
            "status, brief, origin) VALUES (%(channel_id)s, %(design_id)s, "
            "%(name)s, %(description)s, %(status)s, %(brief)s, %(origin)s) "
            "RETURNING *",
            _entry_values(entry),
        )

    def ensure(self, entry: NewDesignEntry) -> DesignEntry:
        self._run(
            "INSERT INTO design_entries (channel_id, design_id, name, description, "
            "status, brief, origin) VALUES (%(channel_id)s, %(design_id)s, "
            "%(name)s, %(description)s, %(status)s, %(brief)s, %(origin)s) "
            "ON CONFLICT (channel_id, design_id) DO NOTHING",
            _entry_values(entry),
        )
        return self._one(
            DesignEntry,
            "SELECT * FROM design_entries "
            "WHERE channel_id = %(channel_id)s AND design_id = %(design_id)s",
            vars(entry),
        )

    def mark_ready(self, design_id: str, description: str) -> DesignEntry:
        return self._one(
            DesignEntry,
            "INSERT INTO design_entries (channel_id, design_id, description, status) "
            "VALUES (%(channel_id)s, %(design_id)s, %(description)s, 'ready') "
            "ON CONFLICT (channel_id, design_id) DO UPDATE SET status = 'ready', "
            "description = coalesce(design_entries.description, "
            "excluded.description) RETURNING *",
            {
                "channel_id": DEFAULT_CHANNEL,
                "design_id": design_id,
                "description": description,
            },
        )

    def lock(self) -> None:
        self._run("SELECT pg_advisory_xact_lock(%(key)s)", {"key": _LIBRARY_LOCK})

    def get(self, design_id: str) -> DesignEntry | None:
        return self._first(
            DesignEntry,
            "SELECT * FROM design_entries "
            "WHERE channel_id = %(channel_id)s AND design_id = %(design_id)s",
            {"channel_id": DEFAULT_CHANNEL, "design_id": design_id},
        )

    def save(self, entry: DesignEntry) -> None:
        self._run(
            "UPDATE design_entries SET name = %(name)s, "
            "description = %(description)s, status = %(status)s WHERE id = %(id)s",
            vars(entry) | {"brief": None},
        )

    def remove_picture(self, picture_id: int) -> None:
        self._run("DELETE FROM design_pictures WHERE id = %(id)s", {"id": picture_id})

    def list_all(self) -> list[DesignEntry]:
        return self._fetch(DesignEntry, "SELECT * FROM design_entries ORDER BY id", {})

    def add_picture(self, picture: NewDesignPicture) -> DesignPicture:
        return self._one(
            DesignPicture,
            "INSERT INTO design_pictures (channel_id, entry_id, kind, file_name, "
            "position, source) VALUES (%(channel_id)s, %(entry_id)s, %(kind)s, "
            "%(file_name)s, %(position)s, %(source)s) RETURNING *",
            vars(picture),
        )

    def replace_stills(self, entry: DesignEntry, file_names: Sequence[str]) -> None:
        self._run(
            "DELETE FROM design_pictures "
            "WHERE entry_id = %(entry_id)s AND kind = 'still'",
            {"entry_id": entry.id},
        )
        for position, file_name in enumerate(file_names, start=1):
            self.add_picture(
                NewDesignPicture(
                    entry_id=entry.id,
                    kind="still",
                    file_name=file_name,
                    position=position,
                    channel_id=entry.channel_id,
                )
            )

    def list_pictures(self) -> list[DesignPicture]:
        return self._fetch(
            DesignPicture,
            "SELECT * FROM design_pictures ORDER BY entry_id, kind, position, id",
            {},
        )


def _entry_values(entry: NewDesignEntry) -> dict[str, object]:
    # None stays SQL NULL: as JSON it would be a brief.
    brief = None if entry.brief is None else Jsonb(entry.brief)
    return {**vars(entry), "brief": brief}


@dataclass(frozen=True)
class _Fingerprint:
    value: str


class _Changes(_Table):
    def fingerprint(self) -> str:
        # A row's xmin is new after every insert and update, whenever it commits;
        # a deleted row's id is missing. Counts and `updated_at` would miss some.
        return self._one(
            _Fingerprint,
            "SELECT md5(string_agg(source || ':' || id || ':' || version, ',' "
            "ORDER BY source, id)) AS value FROM ("
            "SELECT 'ideas' AS source, id, xmin::text AS version FROM ideas "
            "UNION ALL SELECT 'serials', id, xmin::text FROM serials "
            "UNION ALL SELECT 'episodes', id, xmin::text FROM episodes "
            "UNION ALL SELECT 'step_runs', id, xmin::text FROM step_runs "
            "UNION ALL SELECT 'decisions', id, xmin::text FROM decisions "
            "UNION ALL SELECT 'usage', id, xmin::text FROM usage "
            "UNION ALL SELECT 'publications', id, xmin::text FROM publications "
            "UNION ALL SELECT 'draft_attempts', id, xmin::text FROM draft_attempts "
            "UNION ALL SELECT 'design_jobs', id, xmin::text FROM design_jobs "
            "UNION ALL SELECT 'design_ties', id, xmin::text FROM design_ties "
            "UNION ALL SELECT 'design_entries', id, xmin::text FROM design_entries "
            "UNION ALL SELECT 'design_pictures', id, xmin::text FROM design_pictures "
            "UNION ALL SELECT 'trend_analyses', id, xmin::text FROM trend_analyses "
            # So that an empty database has a value too.
            "UNION ALL SELECT '', 0, '') AS rows",
            {},
        ).value


class _PostgresStore:
    def __init__(self, connection: _Connection) -> None:
        self.serials = _Serials(connection)
        self.ideas = _Ideas(connection)
        self.episodes = _Episodes(connection)
        self.step_runs = _StepRuns(connection)
        self.agent_runs = _AgentRuns(connection)
        self.decisions = _Decisions(connection)
        self.usage = _Usage(connection)
        self.publications = _Publications(connection)
        self.draft_attempts = _DraftAttempts(connection)
        self.telegram_messages = _TelegramMessages(connection)
        self.analyses = _Analyses(connection)
        self.design_jobs = _DesignJobs(connection)
        self.design_ties = _DesignTies(connection)
        self.design_library = _DesignLibrary(connection)
        self.changes = _Changes(connection)


@contextmanager
def open_store(address: Secret) -> Iterator[Store]:
    """All repositories in one transaction, on a database that is migrated."""
    with _transaction(address) as connection:
        if migrator.pending(connection, migrator.read_migrations(migrator.MIGRATIONS)):
            raise StorageError(_NOT_MIGRATED)
        yield _PostgresStore(connection)


def migrate(address: Secret, folder: Path = migrator.MIGRATIONS) -> list[str]:
    """Apply the pending migrations and return their names.

    Also creates or updates the tables of the pipeline's checkpoint saver.
    """
    migrations = migrator.read_migrations(folder)
    with _transaction(address) as connection:
        applied = migrator.apply(connection, migrations)
    set_up_saver(address)
    return applied


@contextmanager
def _saver_connection(address: Secret) -> Iterator[_Connection]:
    """A connection the way the checkpoint saver needs it: no transaction of ours."""
    connection = connect(address)
    try:
        connection.row_factory = dict_row
        connection.prepare_threshold = 0
        yield connection
    except psycopg.Error as error:
        raise storage_error(error) from None
    finally:
        connection.close()


def set_up_saver(address: Secret) -> None:
    # The saver builds indexes concurrently, which no transaction may surround.
    with _saver_connection(address) as connection:
        # Asked again and again rather than waited for: the index builder waits
        # for every running statement, so a waiting one would deadlock with it.
        while not _try_lock(connection, _SAVER_SETUP_LOCK):
            time.sleep(0.1)
        PostgresSaver(connection).setup()


def _try_lock(connection: _Connection, key: int) -> bool:
    """A lock held until the connection closes."""
    row = connection.execute(
        "SELECT pg_try_advisory_lock(%s) AS locked", [key]
    ).fetchone()
    return bool(row and row["locked"])


@contextmanager
def open_saver(address: Secret) -> Iterator[BaseCheckpointSaver[str]]:
    """The pipeline's checkpoint saver, on tables that `migrate` has set up."""
    with _saver_connection(address) as connection:
        row = connection.execute(
            "SELECT to_regclass('checkpoint_migrations') IS NOT NULL AS found"
        ).fetchone()
        if row and row["found"]:
            row = connection.execute(
                "SELECT count(*) = %s AS found FROM checkpoint_migrations",
                [len(PostgresSaver.MIGRATIONS)],
            ).fetchone()
        if not (row and row["found"]):
            raise StorageError(_NOT_MIGRATED)
        # The default would call any function a stored row names. The pipeline
        # saves plain JSON values only, so nothing has to be let through.
        serde = JsonPlusSerializer(allowed_msgpack_modules=None)
        yield PostgresSaver(connection, serde=serde)
