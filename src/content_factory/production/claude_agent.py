"""Runs a role through `claude -p`, as the `Agent` of the steps."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from content_factory.agent_run import InvalidResult, Outcome, PlanLimit, Success
from content_factory.production.ports import (
    InvalidAgentResult,
    PlanReached,
    StepFailed,
)
from content_factory.production.roles import Role


class ClaudeAgent:
    def __init__(
        self,
        run_role: Callable[..., Outcome],
        *,
        data_dir: Path,
        working_folder: Path,
        run_id: str | None,
    ) -> None:
        self._run_role = run_role
        self._data_dir = data_dir
        self._working_folder = working_folder
        self._run_id = run_id

    def run(self, role: Role, task: str, result_schema: dict[str, Any]) -> Any:
        outcome = self._run_role(
            role=role.name,
            instructions=role.instructions(),
            task=task,
            working_folder=self._working_folder,
            model=role.model,
            time_limit=role.time_limit,
            result_schema=result_schema,
            reads_web=role.reads_web,
            data_dir=self._data_dir,
            run=self._run_id,
            max_turns=role.max_turns,
            folder_only=role.folder_only,
        )
        if isinstance(outcome, Success):
            return outcome.result
        if isinstance(outcome, PlanLimit):
            raise PlanReached(outcome.message, outcome.resets_at, outcome.reset_text)
        failure = (
            InvalidAgentResult if isinstance(outcome, InvalidResult) else StepFailed
        )
        raise failure(f"{role.name}: {outcome.outcome}: {outcome.message}")
