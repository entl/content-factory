"""Lost connections, errors from Telegram and the database, and the token."""

import logging
import traceback

import pytest
from fake_telegram import TOKEN, URL, Failure, Stop, World, broken

from content_factory.decisions import DecisionService
from content_factory.errors import StorageError, TelegramBotError
from content_factory.settings import Secret
from content_factory.storage.records import Answer, AnswerResult
from content_factory.telegram.client import TelegramError
from content_factory.telegram.https_client import HttpsTelegramClient


def assert_token_hidden(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    output = capsys.readouterr()
    for text in (caplog.text, output.out, output.err):
        assert TOKEN not in text
        assert "DISTINCTIVE" not in text
        assert "SECRET-WORDS" not in text


def lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


def test_an_answer_given_while_offline_is_saved_later(
    world: World,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    decision = world.open()
    world.run()
    world.server.tap(world.server.with_buttons[0], "Approve")
    world.server.offline = True
    stop = Stop()

    def reconnect() -> None:
        world.server.offline = len(stop.waits) < 7

    stop.on_wait = reconnect

    world.run(stop=stop)

    assert stop.waits == [1, 2, 4, 8, 16, 30, 30]
    assert world.decision(decision.id).answer == "approve"
    lost, back = lines(caplog)
    assert lost.startswith("Lost the connection to Telegram (getUpdates: ")
    assert back.startswith("Working again")
    assert_token_hidden(caplog, capsys)


@pytest.mark.parametrize(
    "failure",
    [broken(), Failure(status=500), Failure(error=RuntimeError(URL))],
    ids=["reset", "500", "any"],
)
def test_a_decision_whose_sending_broke_is_delivered_later(
    failure: Failure,
    world: World,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.open()
    world.open(subject="script")
    world.server.failures["sendMessage"] = [failure]

    world.run(rounds=2)

    # The one that failed did not hold back the other.
    first, second = world.server.with_buttons
    assert "script" in first.text and "vision" in second.text
    assert_token_hidden(caplog, capsys)


def test_a_429_is_waited_out(
    world: World,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.open()
    world.server.failures["sendMessage"] = [Failure(status=429, retry_after=7)]
    world.server.failures["getUpdates"] = [Failure(status=429, retry_after=3)]

    stop = world.run(rounds=2)

    assert stop.waits == [7, 3]
    assert len(world.server.with_buttons) == 1
    assert_token_hidden(caplog, capsys)


def test_a_409_is_reported_and_retried(
    world: World,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.server.failures["getUpdates"] = [Failure(status=409)] * 2

    stop = world.run(rounds=3)

    assert stop.waits == [1, 2]
    assert "Another program or a webhook is using this bot" in lines(caplog)[0]
    assert len(lines(caplog)) == 2
    assert_token_hidden(caplog, capsys)


@pytest.mark.parametrize("status", [403, 400])
def test_a_refused_message_is_tried_again_after_5_minutes(
    status: int,
    world: World,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.open()
    world.open(subject="script")
    world.server.failures["sendMessage"] = [Failure(status=status)]
    bot = world.bot()
    stop = Stop()
    polls: list[int] = []

    def advance(method: str) -> None:
        if method == "getUpdates":
            polls.append(len(world.server.with_buttons))
            world.clock.now += 100
            if len(polls) == 5:
                stop.set()

    world.server.on_request = advance
    bot.run(stop)

    assert polls == [1, 1, 1, 2, 2]
    assert "press Start" in lines(caplog)[0]
    assert stop.waits == []
    assert_token_hidden(caplog, capsys)


@pytest.mark.parametrize("status", [401, 404])
def test_a_refused_token_ends_the_bot(status: int, world: World) -> None:
    world.server.always["getUpdates"] = Failure(status=status)

    with pytest.raises(TelegramBotError, match="refused TELEGRAM_BOT_TOKEN") as error:
        world.run()

    shown = "".join(traceback.format_exception(error.value))
    assert "DISTINCTIVE" not in shown and "SECRET-WORDS" not in shown


def test_a_database_error_does_not_lose_an_answer(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    decision = world.open()
    world.run()
    world.server.tap(world.server.with_buttons[0], "Approve")
    real = DecisionService.answer
    failures = [StorageError("database error: gone")]

    def answer(self: DecisionService, decision_id: int, given: Answer) -> AnswerResult:
        if failures:
            raise failures.pop()
        return real(self, decision_id, given)

    monkeypatch.setattr(DecisionService, "answer", answer)

    stop = world.run(rounds=2)

    assert stop.waits == [1]
    assert world.decision(decision.id).answer == "approve"
    assert world.server.offsets[-3:] == [None, None, 2]
    assert_token_hidden(caplog, capsys)


def test_a_bad_update_does_not_block_the_next(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    decision = world.open()
    world.run()

    def unexpected(*args: object) -> None:
        raise RuntimeError(URL)

    message = world.server.with_buttons[0]
    world.server.add_update(callback_query="nonsense")
    world.server.add_update(edited_message={})
    world.server.tap(message, "Approve")
    world.run()

    assert world.decision(decision.id).answer == "approve"
    assert lines(caplog) == ["Skipped an update: MalformedUpdate"] * 2

    caplog.clear()
    monkeypatch.setattr(DecisionService, "answer", unexpected)
    world.server.tap(message.message_id, f"reject:{decision.id}")
    world.server.write("hello")
    world.run()

    assert lines(caplog) == ["Skipped an update: RuntimeError"]
    assert world.server.sent[-1].text.startswith("To send instructions")
    assert world.server.updates == []
    assert_token_hidden(caplog, capsys)


def test_a_tap_that_cannot_be_answered_keeps_the_answer(world: World) -> None:
    decision = world.open()
    world.run()
    world.server.tap(world.server.with_buttons[0], "Approve")
    world.server.always["answerCallbackQuery"] = Failure(status=400)

    world.run(rounds=2)

    assert world.decision(decision.id).answer == "approve"
    assert world.server.requests.count("answerCallbackQuery") == 1
    assert world.server.requests.count("editMessageText") == 1


@pytest.mark.parametrize("status, tries", [(400, 1), (500, 2)])
def test_a_failed_edit(status: int, tries: int, world: World) -> None:
    world.open()
    world.run()
    world.server.tap(world.server.with_buttons[0], "Approve")
    world.server.failures["editMessageText"] = [Failure(status=status)]

    world.run(rounds=3)

    assert world.server.requests.count("editMessageText") == tries


def test_an_unexpected_error_on_one_item_is_logged_by_type(
    world: World,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(*args: object) -> None:
        raise RuntimeError(URL)

    world.write_file("a.png")
    world.open(material="a.png")
    world.open(subject="script")
    caplog.set_level(logging.INFO)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "content_factory.telegram.material_files.MaterialFiles.read", fail
        )
        world.run()

    assert lines(caplog) == ["Sending failed: RuntimeError"]
    [message] = world.server.with_buttons
    assert "script" in message.text
    assert_token_hidden(caplog, capsys)


@pytest.mark.parametrize(
    "failure",
    [Failure(error=RuntimeError(URL)), Failure(status=400), None],
    ids=["broken", "refused", "unreachable"],
)
def test_an_error_of_the_client_never_holds_the_token(
    failure: Failure | None, world: World
) -> None:
    client = HttpsTelegramClient(Secret(TOKEN))
    if failure is None:
        world.server.offline = True
    else:
        world.server.always["sendMessage"] = failure

    with pytest.raises(TelegramError) as error:
        client.send_message(1, "private words")

    shown = "".join(traceback.format_exception(error.value)) + repr(client)
    for secret in ("DISTINCTIVE", "SECRET-WORDS", "private words"):
        assert secret not in shown.replace('send_message(1, "private words")', "")


def test_a_refused_reply_says_the_owner_must_press_start(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.server.write("hello")
    world.server.failures["sendMessage"] = [Failure(status=403)]

    world.run()

    [line] = lines(caplog)
    assert "press Start" in line
