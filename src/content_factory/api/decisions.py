"""The owner's decisions, as the API reads and answers them."""

from typing import cast, get_args

from content_factory.api.inputs import InvalidInput, clean_text, is_id
from content_factory.decisions import DecisionService
from content_factory.design_library.errors import RefusedChange
from content_factory.pipeline.vision_choices import VisionChoice, VisionChoices
from content_factory.storage.records import Answer, AnswerResult, Decision, Verdict
from content_factory.storage.repositories import OpenStore


class OwnerDecisions:
    """Who asks is not checked here: see `content_factory.api.access`."""

    def __init__(
        self,
        open_store: OpenStore,
        service: DecisionService,
        choices: VisionChoices,
    ) -> None:
        self._open_store = open_store
        self._service = service
        self._choices = choices

    def designs(self, decision: Decision) -> VisionChoice | None:
        """The designs that may be chosen when answering it."""
        return self._choices.of(decision)

    def list_open(self) -> list[Decision]:
        with self._open_store() as store:
            return store.decisions.list_open()

    def get(self, decision_id: int) -> Decision | None:
        if not is_id(decision_id):
            return None
        with self._open_store() as store:
            return store.decisions.get(decision_id)

    def answer(
        self,
        decision_id: int,
        verdict: str,
        instructions: str | None,
        design: str | None = None,
    ) -> AnswerResult | None:
        """None when there is no such decision; the first answer wins.

        Raises `RefusedChange` when the design cannot be chosen any more.
        """
        answer = _answer(verdict, instructions, design)
        decision = self.get(decision_id)
        if decision is None:
            return None
        # A later answer is dropped anyway, so nothing about it is refused.
        if decision.answer is None and answer.answer == "approve":
            refusal = self._choices.refusal(decision, design)
            if refusal is not None:
                raise RefusedChange(refusal)
        return self._service.answer(decision_id, answer)


def _answer(verdict: str, instructions: str | None, design: str | None) -> Answer:
    if verdict not in get_args(Verdict):
        raise InvalidInput(f"the answer is one of {', '.join(get_args(Verdict))}")
    if verdict == "request_changes":
        instructions = clean_text(instructions or "", "instructions")
    elif instructions is not None:
        raise InvalidInput("instructions go with request_changes only")
    if design is not None and verdict != "approve":
        raise InvalidInput("a design is chosen with approve only")
    return Answer(
        answer=cast(Verdict, verdict),
        answered_via="ui",
        instructions=instructions,
        choice=design,
    )
