"""The words of every message. Plain text, inside Telegram's limits."""

from dataclasses import dataclass

from content_factory.publish_confirmation import Draft
from content_factory.storage.records import (
    AnswerChannel,
    Decision,
    Verdict,
    WaitingSerial,
)
from content_factory.telegram.limits import MESSAGE_UNITS, shorten, split_under, units

_SUBJECT_UNITS = 500
_PATH_UNITS = 200
_PATHS_LISTED = 10
_VERDICTS: dict[Verdict, str] = {
    "approve": "approved",
    "reject": "rejected",
    "request_changes": "changes requested",
}
_CHANNELS: dict[AnswerChannel, str] = {"telegram": "Telegram", "ui": "the UI"}

HINT = "To send instructions, reply to a decision message."
OUT_OF_DATE = "This message is out of date. Nothing changed."
TEXT_ONLY = "Only text can be used as instructions."
ASKED_FOR_CHANGES = "Reply with the changes."
CONFIRMED = "Confirmed as published."


@dataclass(frozen=True)
class Place:
    """Where in the story a decision belongs, as far as it says."""

    serial_slug: str | None = None
    episode_number: int | None = None


@dataclass(frozen=True)
class Unsent:
    path: str  # inside DATA_DIR
    why: str


@dataclass(frozen=True)
class NotSent:
    """What of the material did not reach the owner."""

    paths: tuple[Unsent, ...] = ()
    incomplete_folder: str | None = None


@dataclass(frozen=True)
class DecisionMessages:
    before: tuple[str, ...]  # the reason, when the last message cannot hold it
    with_buttons: str


def _title(decision: Decision) -> str:
    kind = "Approval" if decision.kind == "approval" else "Escalation"
    return f"{kind}: {shorten(decision.subject, _SUBJECT_UNITS)}"


def _place_lines(place: Place) -> list[str]:
    if place.serial_slug is None:
        return []
    line = f"Serial: {shorten(place.serial_slug, _SUBJECT_UNITS)}"
    if place.episode_number is not None:
        line += f", episode {place.episode_number}"
    return [line]


def _not_sent_lines(not_sent: NotSent) -> list[str]:
    lines = []
    if not_sent.paths:
        lines += ["", "Not sent:"]
        lines += [
            f"- {shorten(each.path, _PATH_UNITS)} ({each.why})"
            for each in not_sent.paths[:_PATHS_LISTED]
        ]
        rest = len(not_sent.paths) - _PATHS_LISTED
        if rest > 0:
            lines.append(f"- and {rest} more")
    if not_sent.incomplete_folder is not None:
        folder = shorten(not_sent.incomplete_folder, _PATH_UNITS)
        lines += ["", f"Not everything in {folder} was sent."]
    return lines


def decision_messages(
    decision: Decision, place: Place, not_sent: NotSent
) -> DecisionMessages:
    head = [_title(decision), *_place_lines(place)]
    tail = _not_sent_lines(not_sent)
    whole = "\n".join([*head, f"Reason: {decision.reason}", *tail])
    if units(whole) <= MESSAGE_UNITS:
        return DecisionMessages((), whole)
    before = split_under(f"Reason ({_title(decision)}):\n", decision.reason)
    pointer = "Reason: in the message(s) above."
    return DecisionMessages(tuple(before), "\n".join([*head, pointer, *tail]))


def outcome(decision: Decision) -> str:
    """How a settled decision was decided, such as `approved in the UI`."""
    assert decision.answer is not None and decision.answered_via is not None
    return f"{_VERDICTS[decision.answer]} in {_CHANNELS[decision.answered_via]}"


def saved(decision: Decision) -> str:
    return f"Saved: {outcome(decision)}."


def already_decided(decision: Decision) -> str:
    return f"Already decided: {outcome(decision)}."


def settled_decision(decision: Decision, place: Place) -> str:
    head = "\n".join(
        [f"Decided: {outcome(decision)}", _title(decision), *_place_lines(place)]
    )
    reason = f"\nReason: {decision.reason}"
    instructions = (
        f"\nInstructions: {decision.instructions}" if decision.instructions else ""
    )
    room = MESSAGE_UNITS - units(head)
    # Each of the two gets half, or more when the other one needs less.
    reason = shorten(reason, max(room - units(instructions), room // 2))
    return head + reason + shorten(instructions, room - units(reason))


def ask_for_changes(decision: Decision, place: Place) -> str:
    lines = [_title(decision), *_place_lines(place)]
    return "\n".join([*lines, "Reply to this message with the changes you want."])


def _draft_lines(draft: Draft) -> list[str]:
    place = Place(draft.serial_slug, draft.episode_number)
    return [
        *_place_lines(place),
        f"Platform: {shorten(draft.platform, _SUBJECT_UNITS)}",
    ]


def unconfirmed_draft(draft: Draft) -> str:
    return "\n".join(
        [
            "Draft waiting to be published",
            *_draft_lines(draft),
            "Tap Published once you have published it.",
        ]
    )


def design_wait(wait: WaitingSerial) -> str:
    return "\n".join(
        [
            "Waiting for a design",
            *_place_lines(Place(wait.serial_slug)),
            f"Design: {shorten(wait.design_name, _SUBJECT_UNITS)}",
            "Production starts by itself once you approve the design.",
        ]
    )


def confirmed_draft(draft: Draft) -> str:
    return "\n".join(["Published", *_draft_lines(draft)])
