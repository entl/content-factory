"""Open, answer and repeat decisions (docs/spec.md section 6).

Every operation saves in a store of its own and closes it before a notifier is
called, so no transaction stays open while a notifier waits for the network.
"""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from content_factory.errors import InstructionsError, StorageError
from content_factory.material import path_in_data_dir
from content_factory.notifiers import Notifier, Notifiers
from content_factory.storage.records import (
    Answer,
    AnswerResult,
    Decision,
    NewDecision,
)
from content_factory.storage.repositories import OpenStore

REPEAT_AFTER = timedelta(hours=24)

_log = logging.getLogger(__name__)


class DecisionService:
    def __init__(
        self, open_store: OpenStore, data_dir: Path, notifiers: Sequence[Notifier]
    ) -> None:
        self._open_store = open_store
        self._data_dir = data_dir
        self._notifiers = Notifiers(notifiers)

    def open(self, decision: NewDecision) -> Decision:
        """A step run opens one decision: asking for it again returns that one."""
        if decision.material is not None:
            material = path_in_data_dir(decision.material, self._data_dir)
            decision = replace(decision, material=material)
        with self._open_store() as store:
            opened = None
            if decision.step_run_id is not None:
                opened = store.decisions.get_for_step_run(decision.step_run_id)
            if opened is None:
                opened = store.decisions.open(decision)
        # One asked before, or already answered, is not announced as new again.
        unasked = opened.asked_at is None and opened.answer is None
        if unasked and self._notifiers.new(opened):
            return self._record_asked(opened)
        return opened

    def answer(self, decision_id: int, answer: Answer) -> AnswerResult:
        """The first answer wins and is announced; a later one changes nothing."""
        instructions = (answer.instructions or "").strip()
        if answer.answer == "request_changes" and not instructions:
            raise InstructionsError("request changes needs instructions")
        with self._open_store() as store:
            result = store.decisions.answer(decision_id, answer)
        if result.recorded:
            self._notifiers.settled(result.decision)
        return result

    def repeat(self) -> None:
        """Ask again about every open decision that is due."""
        with self._open_store() as store:
            due = store.decisions.list_due(REPEAT_AFTER)
        for decision in due:
            try:
                self._repeat_one(decision.id)
            except StorageError as error:
                _log_storage_failure("repeat", decision.id, error)

    def _repeat_one(self, decision_id: int) -> None:
        # Read again: it may have been answered while others were announced.
        with self._open_store() as store:
            decision = store.decisions.get(decision_id)
        if decision is None or decision.answer is not None:
            return
        if self._notifiers.repeated(decision):
            self._record_asked(decision)

    def _record_asked(self, decision: Decision) -> Decision:
        """The decision as stored. A failure leaves it due, and is only logged."""
        try:
            with self._open_store() as store:
                return store.decisions.mark_asked(decision.id)
        except StorageError as error:
            # Raising would make the caller of `open` open the decision twice.
            _log_storage_failure("saving asked_at", decision.id, error)
            return decision


def _log_storage_failure(action: str, decision_id: int, error: StorageError) -> None:
    _log.error(
        "%s failed for decision %d: %s", action, decision_id, type(error).__name__
    )
