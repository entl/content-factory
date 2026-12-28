"""Sending decisions and publications, and taking the owner's answers."""

import threading
from datetime import timedelta

import pytest
from fake_telegram import (
    OWNER,
    STRANGER,
    TOKEN,
    FakeTelegram,
    Sent,
    Stop,
    World,
)

from content_factory.decisions import DecisionService
from content_factory.storage.postgres import open_store
from content_factory.storage.records import (
    Answer,
    Decision,
    NewEpisode,
    NewSerial,
    Verdict,
)
from content_factory.telegram.limits import split, units


def answer_in_ui(world: World, decision: Decision, verdict: Verdict) -> None:
    with open_store(world.database) as store:
        store.decisions.answer(decision.id, Answer(answer=verdict, answered_via="ui"))


def the_message(telegram: FakeTelegram) -> Sent:
    [message] = telegram.with_buttons
    return message


def test_a_decision_inserted_through_the_store_is_sent(world: World) -> None:
    with open_store(world.database) as store:
        serial = store.serials.add(NewSerial(slug="fox", status="production"))
        episode = store.episodes.add(
            NewEpisode(serial_id=serial.id, number=3, status="production")
        )
    world.open(
        "three rounds failed",
        kind="escalation",
        subject="the animation",
        serial_id=serial.id,
        episode_id=episode.id,
    )

    world.run()

    message = the_message(world.server)
    assert message.text == (
        "Escalation: the animation\nSerial: fox, episode 3\nReason: three rounds failed"
    )
    assert list(message.buttons) == ["Approve", "Reject", "Request changes"]
    assert message.markup is not None
    assert [len(row) for row in message.markup["inline_keyboard"]] == [2, 1]


def test_asked_at_of_another_notifier_does_not_matter(world: World) -> None:
    decision = world.open()
    with open_store(world.database) as store:
        asked = store.decisions.mark_asked(decision.id)

    world.run()

    assert the_message(world.server).text.startswith("Approval: vision")
    assert world.decision(decision.id) == asked


@pytest.mark.parametrize("button, reply", [("Approve", None), (None, "shorter")])
def test_a_new_instance_sends_nothing_again_and_takes_answers(
    button: str | None, reply: str | None, world: World
) -> None:
    decision = world.open()
    world.run()
    message = the_message(world.server)

    if button:
        world.server.tap(message, button)
    else:
        world.server.write(reply, message)
    world.run()

    assert world.server.with_buttons == []  # settled, and nothing sent afresh
    assert world.server.sent[0] == message
    saved = world.decision(decision.id)
    assert saved.answer == ("approve" if button else "request_changes")
    assert saved.answered_via == "telegram"


@pytest.mark.parametrize(
    "age, answered, sent",
    [
        (timedelta(hours=23, minutes=59), False, 1),
        (timedelta(hours=24, seconds=1), False, 2),
        (timedelta(hours=48), True, 1),
    ],
)
def test_an_open_decision_is_sent_again_after_24_hours(
    age: timedelta, answered: bool, sent: int, world: World
) -> None:
    decision = world.open()
    world.run()
    if answered:
        answer_in_ui(world, decision, "approve")
    world.age_messages(age)

    world.run(rounds=2)

    assert len(world.server.sent) == sent


@pytest.mark.parametrize(
    "button, verdict, shown",
    [("Approve", "approve", "approved"), ("Reject", "reject", "rejected")],
)
def test_a_tap_saves_the_verdict_and_removes_the_buttons(
    button: str, verdict: str, shown: str, world: World
) -> None:
    decision = world.open()
    world.run()
    message = the_message(world.server)

    world.server.tap(message, button)
    world.run()

    saved = world.decision(decision.id)
    assert (saved.answer, saved.answered_via) == (verdict, "telegram")
    assert world.server.tap_answers == [f"Saved: {shown} in Telegram."]
    assert message.markup is None
    assert message.text == (
        f"Decided: {shown} in Telegram\nApproval: vision\nReason: ready to judge"
    )


def test_request_changes_asks_for_text_and_saves_the_reply(world: World) -> None:
    decision = world.open()
    world.run()
    message = the_message(world.server)

    world.server.tap(message, "Request changes")
    bot = world.bot()
    world.run(bot)

    assert world.decision(decision.id).answer is None
    prompt = world.server.sent[-1]
    assert prompt.markup == {"force_reply": True}
    assert "Approval: vision" in prompt.text

    world.server.write("make it shorter", prompt)
    world.run(bot)

    saved = world.decision(decision.id)
    assert (saved.answer, saved.instructions) == ("request_changes", "make it shorter")
    assert world.server.sent[-1].text == "Saved: changes requested in Telegram."
    assert "Instructions: make it shorter" in message.text
    assert message.markup is None


@pytest.mark.parametrize("target", ["decision", "material"])
def test_a_direct_reply_is_a_request_for_changes(target: str, world: World) -> None:
    world.write_file("notes.md", b"the notes")
    decision = world.open(material="notes.md")
    world.run()
    material, message = world.server.sent

    world.server.write("redo", message if target == "decision" else material)
    world.run()

    saved = world.decision(decision.id)
    assert (saved.answer, saved.instructions) == ("request_changes", "redo")


def test_a_reply_without_text_is_refused(world: World) -> None:
    decision = world.open()
    world.run()

    world.server.write(None, the_message(world.server))
    world.run()

    assert world.decision(decision.id).answer is None
    assert world.server.sent[-1].text == "Only text can be used as instructions."


def test_an_answer_from_the_ui_is_shown_on_every_message(world: World) -> None:
    decision = world.open()
    world.run()
    world.age_messages(timedelta(hours=25))
    world.run()
    first, second = world.server.with_buttons
    old_buttons = first.buttons

    answer_in_ui(world, decision, "reject")
    world.run()

    for message in (first, second):
        assert message.markup is None
        assert message.text.startswith("Decided: rejected in the UI\n")
    kept = world.decision(decision.id)

    world.server.tap(first.message_id, old_buttons["Approve"])
    world.server.tap(first.message_id, old_buttons["Request changes"])
    world.server.write("no, redo", second)
    world.run()

    assert world.decision(decision.id) == kept
    told = "Already decided: rejected in the UI."
    assert world.server.tap_answers == [told, told]
    assert world.server.sent[-1].text == told


@pytest.mark.parametrize(
    "who",
    [
        {"sender": STRANGER, "chat": STRANGER},
        {"sender": STRANGER},
        {"chat": -100, "chat_type": "group"},
        {"chat_type": "group"},
    ],
    ids=["stranger", "stranger in the chat", "owner in a group", "not private"],
)
def test_only_the_owner_in_their_private_chat_is_heard(
    who: dict[str, object], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    decision = world.open()
    draft = world.draft()
    world.run()
    message, published = world.server.with_buttons
    before = len(world.server.requests)

    def forbidden(*args: object) -> None:
        pytest.fail("DecisionService.answer was called")

    monkeypatch.setattr(DecisionService, "answer", forbidden)
    world.server.tap(message, "Approve", **who)  # type: ignore[arg-type]
    world.server.tap(published, "Published", **who)  # type: ignore[arg-type]
    world.server.write("do it", message, **who)  # type: ignore[arg-type]
    world.server.write("/start", **who)  # type: ignore[arg-type]
    world.run()

    assert set(world.server.requests[before:]) == {"getUpdates"}
    assert world.decision(decision.id).answer is None
    with open_store(world.database) as store:
        assert store.publications.list_unpublished() == [draft]


def test_a_tap_without_a_message_counts_as_a_strangers(world: World) -> None:
    decision = world.open()
    world.run()
    world.server.add_update(
        callback_query={"id": "t", "from": {"id": OWNER}, "data": "approve:1"}
    )

    world.run()

    assert world.decision(decision.id).answer is None
    assert world.server.tap_answers == []


def test_a_tap_on_a_message_of_another_item_changes_nothing(world: World) -> None:
    first = world.open()
    second = world.open(subject="script")
    world.run()
    message = world.server.with_buttons[0]

    world.server.tap(message.message_id, f"approve:{second.id}")
    world.server.tap(12345, f"approve:{first.id}")
    world.server.tap(message.message_id, f"published:{first.id}")
    world.server.tap(message.message_id, "nonsense")
    world.run()

    assert world.decision(first.id).answer is None
    assert world.decision(second.id).answer is None
    out_of_date = "This message is out of date. Nothing changed."
    assert world.server.tap_answers == [out_of_date] * 4


def test_other_text_gets_a_hint_and_changes_nothing(world: World) -> None:
    decision = world.open()
    world.draft()
    world.run()
    published = world.server.with_buttons[1]
    before = len(world.server.sent)

    world.server.write("/start")
    world.server.write("make it shorter")
    world.server.write("thanks", published)
    world.run()

    hint = "To send instructions, reply to a decision message."
    assert world.server.texts()[before:] == [hint] * 3
    assert world.decision(decision.id).answer is None


def test_a_draft_is_confirmed_once(world: World) -> None:
    draft = world.draft()
    world.run(rounds=2)
    message = the_message(world.server)
    assert message.text == (
        "Draft waiting to be published\n"
        "Serial: fox, episode 2\n"
        "Platform: tiktok\n"
        "Tap Published once you have published it."
    )
    data = message.buttons["Published"]
    world.age_messages(timedelta(hours=48))
    world.run()
    assert len(world.server.sent) == 1  # not repeated

    world.server.tap(message, "Published")
    world.run()

    def state() -> tuple[object, str]:
        with open_store(world.database) as store:
            publication = store.publications.get(draft.id)
            episode = store.episodes.get_by_id(draft.episode_id)
        assert publication is not None and episode is not None
        return publication.published_at, episode.status

    published_at, status = state()
    assert published_at is not None and status == "published"
    assert message.markup is None
    assert message.text == "Published\nSerial: fox, episode 2\nPlatform: tiktok"

    with open_store(world.database) as store:
        store.episodes.change_status(draft.episode_id, "dropped")
    world.server.tap(message.message_id, data)
    world.run()

    assert state() == (published_at, "dropped")


def test_a_draft_confirmed_elsewhere_is_shown_as_confirmed(world: World) -> None:
    draft = world.draft()
    world.run()
    with open_store(world.database) as store:
        store.publications.confirm_published(draft.id)

    world.run()

    message = world.server.sent[0]
    assert message.text.startswith("Published\n")
    assert message.markup is None


def test_long_texts_fit_telegrams_limits(world: World) -> None:
    reason = "😀 long reason\n" * 700
    decision = world.open(reason, subject="😀" * 900)
    world.run()
    *before, message = world.server.sent

    assert len(before) > 1
    assert all(units(each.text) <= 4096 for each in world.server.sent)
    heading = f"Reason (Approval: {'😀' * 249}…):\n"
    assert all(each.text.startswith(heading) for each in before)
    assert "".join(each.text.removeprefix(heading) for each in before) == reason
    assert "Reason: in the message(s) above." in message.text

    world.server.write("x" * 4000, before[0])
    world.run()

    assert world.decision(decision.id).instructions == "x" * 4000
    assert message.markup is None
    assert units(message.text) <= 4096
    assert message.text.startswith("Decided: changes requested in Telegram\n")
    assert "Instructions: xxx" in message.text


@pytest.mark.parametrize("text", ["a" * 9000, "😀" * 5000, "ab\n" * 4000, "a😀" * 9])
def test_split_keeps_everything_within_the_limit(text: str) -> None:
    pieces = split(text, 10)
    assert "".join(pieces) == text
    assert all(units(piece) <= 10 for piece in pieces)


def test_run_works_in_another_thread_and_stops_while_waiting(world: World) -> None:
    class Waiting(Stop):
        waiting = threading.Event()

        def wait(self, timeout: float | None = None) -> bool:
            self.waiting.set()
            return threading.Event.wait(self, timeout)

    world.server.offline = True
    stop = Waiting()
    thread = threading.Thread(target=world.bot().run, args=(stop,))
    thread.start()
    assert Waiting.waiting.wait(20)

    stop.set()
    thread.join(5)

    assert not thread.is_alive()
    assert TOKEN not in str(world.server.sent)
