import threading
from functools import partial

import pytest
from concurrency import overlapping

from content_factory.errors import SerialLimitError
from content_factory.serials import OpenSerial, Serials
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.records import (
    Answer,
    DecisionKind,
    Episode,
    NewDecision,
    NewEpisode,
    NewSerial,
    Serial,
    SerialStatus,
    Verdict,
)


@pytest.fixture
def serials(database: Secret) -> Serials:
    return Serials(partial(open_store, database))


def add_serial(
    database: Secret, slug: str = "fox", status: SerialStatus = "production"
) -> Serial:
    with open_store(database) as store:
        return store.serials.add(NewSerial(slug=slug, status=status))


def add_episodes(database: Secret, serial: Serial, *numbers: int) -> list[Episode]:
    with open_store(database) as store:
        return [
            store.episodes.add(
                NewEpisode(serial_id=serial.id, number=number, status="pending")
            )
            for number in numbers
        ]


def ask(
    database: Secret,
    serial: Serial | None = None,
    episode: Episode | None = None,
    kind: DecisionKind = "escalation",
) -> int:
    with open_store(database) as store:
        return store.decisions.open(
            NewDecision(
                kind=kind,
                subject="s",
                reason="r",
                serial_id=None if serial is None else serial.id,
                episode_id=None if episode is None else episode.id,
            )
        ).id


def answer(database: Secret, decision_id: int, verdict: Verdict = "approve") -> None:
    with open_store(database) as store:
        store.decisions.answer(
            decision_id,
            Answer(answer=verdict, answered_via="ui", instructions="again"),
        )


def paused_numbers(serials: Serials, serial: Serial) -> list[int]:
    return [episode.number for episode in serials.paused_episodes(serial.id)]


def slugs(database: Secret) -> list[str]:
    with open_store(database) as store:
        return [serial.slug for serial in store.serials.list_all()]


def test_an_escalation_pauses_its_episode_and_the_later_ones(
    database: Secret, serials: Serials
) -> None:
    fox, owl = add_serial(database, "fox"), add_serial(database, "owl")
    # Added out of order: the list goes by number.
    episodes = add_episodes(database, fox, 2, 1, 4, 3)
    add_episodes(database, owl, 1, 2, 3)

    ask(database, fox, episodes[0])

    assert paused_numbers(serials, fox) == [2, 3, 4]
    add_episodes(database, fox, 5)
    assert paused_numbers(serials, fox) == [2, 3, 4, 5]
    assert paused_numbers(serials, owl) == []


@pytest.mark.parametrize("verdict", ["approve", "reject", "request_changes"])
def test_any_verdict_ends_the_pause_and_changes_no_status(
    verdict: Verdict, database: Secret, serials: Serials
) -> None:
    fox = add_serial(database)
    episodes = add_episodes(database, fox, 1, 2)
    decision = ask(database, fox, episodes[1])

    answer(database, decision, verdict)

    assert paused_numbers(serials, fox) == []
    with open_store(database) as store:
        assert store.episodes.list_for_serial(fox.id) == episodes
        assert store.serials.list_all() == [fox]


def test_an_episode_stays_paused_while_any_escalation_covers_it(
    database: Secret, serials: Serials
) -> None:
    fox = add_serial(database)
    episodes = add_episodes(database, fox, 1, 2, 3, 4)
    on_two = ask(database, fox, episodes[1])
    ask(database, fox, episodes[2])

    answer(database, on_two)

    assert paused_numbers(serials, fox) == [3, 4]


def test_what_pauses_a_whole_serial_and_what_pauses_nothing(
    database: Secret, serials: Serials
) -> None:
    fox = add_serial(database)
    episodes = add_episodes(database, fox, 1, 2, 3)

    ask(database)  # no serial
    ask(database, fox, kind="approval")
    ask(database, fox, episodes[0], kind="approval")
    assert paused_numbers(serials, fox) == []
    assert serials.open_serials() == [OpenSerial(fox, paused=False)]

    ask(database, fox)
    assert paused_numbers(serials, fox) == [1, 2, 3]
    assert serials.open_serials() == [OpenSerial(fox, paused=True)]


def test_open_serials_oldest_first(database: Secret, serials: Serials) -> None:
    add_serial(database, "done", "finished")
    older = add_serial(database, "fox", "production")
    add_serial(database, "gone", "dropped")
    newer = add_serial(database, "owl", "vision")
    decision = ask(database, older)

    assert serials.open_serials() == [
        OpenSerial(older, paused=True),
        OpenSerial(newer, paused=False),
    ]
    answer(database, decision)
    assert next(each for each in serials.open_serials() if not each.paused) == (
        OpenSerial(older, paused=False)
    )


def test_start_when_none_is_open(database: Secret, serials: Serials) -> None:
    add_serial(database, "done", "finished")
    add_serial(database, "gone", "dropped")

    started = serials.start("fox", design_id="ink", channel_id="other")

    assert (started.slug, started.status, started.design_id, started.channel_id) == (
        "fox",
        "vision",
        "ink",
        "other",
    )
    assert serials.open_serials() == [OpenSerial(started, paused=False)]


def test_start_when_the_only_open_one_is_paused(
    database: Secret, serials: Serials
) -> None:
    ask(database, add_serial(database))

    assert serials.start("owl").status == "vision"


@pytest.mark.parametrize("status", ["vision", "production"])
def test_no_start_while_the_open_one_is_not_paused(
    status: SerialStatus, database: Secret, serials: Serials
) -> None:
    add_serial(database, "fox", status)

    with pytest.raises(SerialLimitError, match="fox is open and not paused"):
        serials.start("owl")

    assert slugs(database) == ["fox"]


def test_no_third_open_serial_even_if_both_are_paused(
    database: Secret, serials: Serials
) -> None:
    for slug in ("fox", "owl"):
        ask(database, add_serial(database, slug))

    with pytest.raises(SerialLimitError, match="2 serials are already open"):
        serials.start("cat")

    assert slugs(database) == ["fox", "owl"]


@pytest.mark.parametrize("paused_one", [False, True], ids=["none open", "one paused"])
def test_two_starts_at_once_create_one(paused_one: bool, database: Secret) -> None:
    if paused_one:
        ask(database, add_serial(database, "old"))
    refused: list[SerialLimitError] = []

    def start_the_second() -> None:
        try:
            Serials(partial(open_store, database)).start("second")
        except SerialLimitError as error:
            refused.append(error)

    other = threading.Thread(target=start_the_second)
    Serials(overlapping(database, other)).start("first")
    other.join()

    assert len(refused) == 1
    assert slugs(database) == (["old", "first"] if paused_one else ["first"])
