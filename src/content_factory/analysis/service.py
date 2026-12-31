"""The analysis, run between two steps of the pipeline.

Only the pipeline runs it, under its lock, so an analysis found as running was
cut off and is run again.
"""

import logging
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from content_factory.analysis import escalation, rules
from content_factory.analysis.errors import RefusedResult
from content_factory.analysis.idea_keeper import IdeaKeeper
from content_factory.analysis.idea_rules import Kept, KeptDesign, KeptIdea
from content_factory.analysis.ports import (
    Brief,
    Research,
    Researcher,
    TrendMemory,
)
from content_factory.analysis.result import findings
from content_factory.errors import StorageError, UnstorableValue
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.ports import Clock
from content_factory.production.ports import (
    InvalidAgentResult,
    PlanReached,
    StepFailed,
)
from content_factory.storage.records import Analysis
from content_factory.storage.repositories import OpenStore
from content_factory.trends.batch import TrendWrite
from content_factory.trends.errors import TrendError, TrendsBusy

_log = logging.getLogger(__name__)


class TrendAnalysis:
    def __init__(
        self,
        *,
        open_store: OpenStore,
        trends: TrendMemory,
        researcher: Researcher,
        ideas: IdeaKeeper,
        clock: Clock,
        scheduled: bool,
        plan_wait: timedelta,
    ) -> None:
        """`scheduled` is false when only the owner starts analyses.

        `plan_wait` is how long to wait when the plan names no reset time.
        """
        self._open_store = open_store
        self._journal = Journal(open_store)
        self._trends = trends
        self._researcher = researcher
        self._ideas = ideas
        self._clock = clock
        self._scheduled = scheduled
        self._plan_wait = plan_wait

    def run_due(self) -> datetime | None:
        """Do what is due or requested.

        Returns when an analysis that waits for the plan can resume, or None.
        Raises `StorageError`; nothing else, so that production goes on.
        """
        try:
            self._apply_answers()
            return self._advance()
        except StorageError:
            raise
        except Exception as error:  # noqa: BLE001 - production must go on
            _log.error("the trend analysis failed: %s", type(error).__name__)
            return None

    def _advance(self) -> datetime | None:
        analysis = self._pending()
        if analysis is None:
            return None
        # An accepted result needs no role, so no plan either.
        if analysis.result is not None:
            self._apply(analysis)
            return None
        wait = self._journal.plan_wait(self._clock())
        if wait is None:
            self._research(analysis)
            wait = self._journal.plan_wait(self._clock())
        return wait if self._is_unfinished(analysis) else None

    def _pending(self) -> Analysis | None:
        """The unfinished analysis, or a new one when the schedule asks for it."""
        now = self._clock()
        wait = self._journal.plan_wait(now)
        with self._open_store() as store:
            if not self._scheduled:
                store.analyses.discard_scheduled()
            found = store.analyses.unfinished()
            if found is not None or not self._scheduled or wait is not None:
                return found
            if not rules.is_due(now, store.analyses.last_ended()):
                return None
            return store.analyses.request("schedule", "", now)

    def _is_unfinished(self, analysis: Analysis) -> bool:
        with self._open_store() as store:
            found = store.analyses.unfinished()
        return found is not None and found.id == analysis.id

    def _research(self, analysis: Analysis) -> None:
        with self._open_store() as store:
            store.analyses.start(analysis.id)
            read_until = store.analyses.last_read()
        try:
            brief = Brief(analysis.instructions, read_until, self._ideas.request())
            research = self._researcher.research(brief, self._problem_of)
        except PlanReached as limit:
            self._wait(analysis, limit.resets_at)
        except InvalidAgentResult as error:
            self._fail(analysis, escalation.REFUSED, error)
        except StepFailed as error:
            self._fail(analysis, escalation.ROLE_FAILED, error)
        except StorageError:
            raise
        except Exception as error:  # noqa: BLE001 - every failure escalates
            self._fail(analysis, escalation.unexpected(error), type(error).__name__)
        else:
            self._accept(analysis, research, read_until)

    def _accept(
        self,
        analysis: Analysis,
        research: Research,
        read_until: Mapping[str, datetime],
    ) -> None:
        try:
            with self._open_store() as store:
                accepted = store.analyses.accept(
                    analysis.id,
                    research.result,
                    {**read_until, **research.read_until},
                )
        except UnstorableValue as error:
            # Left unfinished, the role would run again and again.
            self._fail(analysis, escalation.NOT_STORED, error)
        else:
            self._apply(accepted)

    def _writes(self, result: Any) -> tuple[TrendWrite, ...]:
        today = self._clock().date()
        writes = rules.writes_for(result, self._trends.listing(), today)
        self._trends.check(writes)
        return writes

    def _problem_of(self, result: Any) -> str | None:
        try:
            self._writes(result)
        except (RefusedResult, TrendError) as error:
            return str(error)
        return None

    def _apply(self, analysis: Analysis) -> None:
        """Save the accepted result; what was cut off is finished, never remade."""
        try:
            with self._trends.changing() as write:
                writes, kept = self._kept_changes(analysis)
                write(writes)
            # After every trend file, and before the analysis counts as done.
            self._ideas.save(kept)
        except TrendsBusy:
            _log.warning("the trends are busy: the analysis is saved later")
        except OSError as error:
            _log.warning("saving the analysis is tried again: %s", type(error).__name__)
        except (RefusedResult, TrendError, UnstorableValue) as error:
            self._fail(analysis, escalation.NOT_APPLIED, error)
        except StorageError:
            raise
        except Exception as error:  # noqa: BLE001 - every failure escalates
            self._fail(analysis, escalation.unexpected(error), type(error).__name__)
        else:
            with self._open_store() as store:
                store.analyses.succeed(analysis.id, self._clock())
            _log.info(
                "the trend analysis saved %d trends, %d ideas and %d designs",
                len(writes),
                len(kept.ideas),
                len(kept.designs),
            )

    def _kept_changes(self, analysis: Analysis) -> tuple[tuple[TrendWrite, ...], Kept]:
        """Stored before the first write: afterwards the result no longer fits,
        and the ideas would be checked against themselves.
        """
        if analysis.changes is not None:
            # One cut off before there were ideas or designs has none stored.
            return (
                tuple(TrendWrite.from_json(each) for each in analysis.changes),
                Kept(
                    tuple(KeptIdea.from_json(each) for each in analysis.ideas or ()),
                    tuple(
                        KeptDesign.from_json(each) for each in analysis.designs or ()
                    ),
                ),
            )
        writes = self._writes(analysis.result)
        found = findings(analysis.result, self._clock().date())
        kept = self._ideas.choose(
            analysis.id,
            found.ideas,
            found.designs,
            rules.linkable_trends(self._trends.listing(), writes),
        )
        with self._open_store() as store:
            store.analyses.keep_changes(
                analysis.id,
                [write.to_json() for write in writes],
                [idea.to_json() for idea in kept.ideas],
                [design.to_json() for design in kept.designs],
            )
        return writes, kept

    def _wait(self, analysis: Analysis, resets_at: datetime | None) -> None:
        now = self._clock()
        if resets_at is None or resets_at <= now:
            resets_at = now + self._plan_wait
        with self._open_store() as store:
            store.analyses.wait(analysis.id, resets_at)

    def _fail(self, analysis: Analysis, cause: str, detail: object) -> None:
        _log.warning("the trend analysis failed: %s", detail)
        with self._open_store() as store:
            decision_id = None
            if not store.analyses.has_open_question():
                decision_id = store.decisions.open(escalation.question(cause)).id
            store.analyses.fail(analysis.id, self._clock(), cause, decision_id)

    def _apply_answers(self) -> None:
        while self._apply_one_answer():
            pass

    def _apply_one_answer(self) -> bool:
        """In one transaction, so that an answer counts exactly once."""
        with self._open_store() as store:
            answered = store.analyses.next_answered()
            if answered is None:
                return False
            analysis_id, decision = answered
            if decision.answer != "reject":
                changes = decision.answer == "request_changes"
                instructions = (decision.instructions or "") if changes else ""
                # Refused when one is unfinished: no second one is started.
                store.analyses.request("owner", instructions.strip(), self._clock())
            store.analyses.mark_answered(analysis_id, self._clock())
        return True
