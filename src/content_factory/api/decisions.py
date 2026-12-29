"""The owner's decisions, as the API reads and answers them."""

from typing import cast, get_args

from content_factory.api.inputs import InvalidInput, clean_text, is_id
from content_factory.decisions import DecisionService
from content_factory.storage.records import Answer, AnswerResult, Decision, Verdict
from content_factory.storage.repositories import OpenStore


class OwnerDecisions:
    """Who asks is not checked here: see `content_factory.api.access`."""

    def __init__(self, open_store: OpenStore, service: DecisionService) -> None:
        self._open_store = open_store
        self._service = service

    def list_open(self) -> list[Decision]:
        with self._open_store() as store:
            return store.decisions.list_open()

    def get(self, decision_id: int) -> Decision | None:
        if not is_id(decision_id):
            return None
        with self._open_store() as store:
            return store.decisions.get(decision_id)

    def answer(
        self, decision_id: int, verdict: str, instructions: str | None
    ) -> AnswerResult | None:
        """None when there is no such decision; the first answer wins."""
        answer = _answer(verdict, instructions)
        if self.get(decision_id) is None:
            return None
        return self._service.answer(decision_id, answer)


def _answer(verdict: str, instructions: str | None) -> Answer:
    if verdict not in get_args(Verdict):
        raise InvalidInput(f"the answer is one of {', '.join(get_args(Verdict))}")
    if verdict == "request_changes":
        instructions = clean_text(instructions or "", "instructions")
    elif instructions is not None:
        raise InvalidInput("instructions go with request_changes only")
    return Answer(
        answer=cast(Verdict, verdict), answered_via="ui", instructions=instructions
    )
