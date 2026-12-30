"""The whole line with fake roles and services (docs/spec.md sections 5 and 6)."""

import socket
import threading
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

import ormsgpack
import psycopg
import pytest
from fakes import Fake, result, run
from langgraph.checkpoint.serde.jsonplus import (
    EXT_CONSTRUCTOR_SINGLE_ARG,
    JsonPlusSerializer,
)
from langsmith import utils as langsmith_utils
from langsmith.utils import tracing_is_enabled
from pipeline_fakes import START, Factory, FakeRoles, KeptConnections

from content_factory import agent_run
from content_factory.agent_run import run_role
from content_factory.errors import StorageError
from content_factory.pipeline.choice import Candidate, Level, choose
from content_factory.pipeline.ports import (
    DraftState,
    DraftStatus,
    EpisodeBrief,
    IdeaConflict,
    SafetyResult,
    ScriptReview,
    VideoReview,
    Vision,
)
from content_factory.production.claude_agent import ClaudeAgent
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.exclusive import ExclusiveRenderer
from content_factory.production.ports import PlanReached, RenderResult, StepFailed
from content_factory.production.roles import SCRIPT_WRITER
from content_factory.publish_confirmation import StorePublishConfirmation
from content_factory.settings import Secret
from content_factory.storage.postgres import open_saver, open_store
from content_factory.storage.records import (
    Answer,
    NewPublication,
    Publication,
    StepRun,
    Verdict,
)
from content_factory.storage.repositories import Store

REVISE = ScriptReview("revise", "too long")
FIX = VideoReview("fix", "the motion stutters", "animation")
DONE = ("started", "finished", ["draft_sent"] * 3)
DROPPED_FROM_2 = ("started", "finished", ["draft_sent", "dropped", "dropped"])


@pytest.fixture
def factory(database: Secret, tmp_path: Path) -> Factory:
    return Factory(database, tmp_path)


def step_runs(factory: Factory, step: str) -> list[StepRun]:
    with factory.open_store() as store:
        runs = [
            run
            for serial in store.serials.list_all()
            for run in store.step_runs.list_for_serial(serial.id)
        ]
    return [each for each in runs if each.step == step]


def only_decision(factory: Factory) -> str:
    (decision,) = factory.open_decisions()
    return decision.reason


# The order of the line


def test_a_serial_runs_from_an_idea_to_three_drafts(factory: Factory) -> None:
    factory.submit()
    assert factory.run() is None
    (question,) = factory.open_decisions()
    assert (question.kind, question.material) == ("approval", "serials/fox/vision.md")

    factory.answer()
    assert factory.run() is None

    assert factory.statuses() == DONE
    assert factory.publications() == 3
    assert factory.open_decisions() == []
    factory.world.assert_no_renders_overlapped()


def test_the_steps_run_in_order_with_sfx_and_animation_together(
    factory: Factory,
) -> None:
    # Each of the two waits until the other has started.
    started = {
        (name, f"ep-0{number}"): threading.Event()
        for name in ("sfx", "animate")
        for number in (1, 2, 3)
    }
    overlapped: list[bool] = []

    def wait_for_the_other(event: str, episode: str) -> None:
        name = event.removeprefix("start:")
        if event.startswith("start:") and name in ("sfx", "animate"):
            other = "animate" if name == "sfx" else "sfx"
            started[name, episode].set()
            overlapped.append(started[other, episode].wait(timeout=20))

    factory.world.hook = wait_for_the_other
    factory.approve_vision()
    factory.run()

    assert overlapped == [True] * 6
    calls = [each for each in factory.world.calls() if "_over" not in each]
    together = ("sfx", "animate", "silent_render", "silent_check")
    ordered = [each for each in calls if each.split(":")[0] not in together]
    episode = [
        "write",
        "review_script",
        "voice",
        "judge_take",
        "post",
        "final_render",
        "final_check",
        "review_video",
        "find_draft",
        "send_draft",
    ]
    assert ordered == ["safety", "vision"] + [
        f"{name}:ep-0{number}" for number in (1, 2, 3) for name in episode
    ]
    for number in (1, 2, 3):
        name = f"ep-0{number}"
        between = calls[
            calls.index(f"judge_take:{name}") + 1 : calls.index(f"post:{name}")
        ]
        assert sorted(between) == sorted(f"{each}:{name}" for each in together)


# Limits and failures


def test_three_rejected_scripts_ask_once_and_no_fourth_is_written(
    factory: Factory,
) -> None:
    factory.world.answers["review_script"] = [REVISE] * 3
    factory.approve_vision()
    factory.run()

    assert "not approved in 3 rounds: too long" in only_decision(factory)
    assert factory.world.count("write") == 3


def test_a_second_bad_take_asks_and_no_third_is_made(factory: Factory) -> None:
    factory.world.answers["judge_take"] = ["noisy", "still noisy"]
    factory.approve_vision()
    factory.run()

    assert "second take is still not good" in only_decision(factory)
    assert factory.world.count("voice") == 2


@pytest.mark.parametrize(
    ("call", "failure"),
    [
        ("review_video", FIX),
        ("silent_render", RenderResult(False, "the kit broke")),
        ("silent_check", False),
        ("final_render", RenderResult(False, "the kit broke")),
        ("final_check", False),
    ],
)
def test_the_third_fault_of_a_video_asks_and_starts_no_third_fix_round(
    factory: Factory, call: str, failure: Any
) -> None:
    factory.world.answers[call] = [failure] * 3
    factory.approve_vision()
    factory.run()

    assert "All 2 fix rounds are used up" in only_decision(factory)
    assert factory.world.count(call) == 3
    assert factory.world.count("voice") == 1
    assert factory.world.count("sfx") == 1


@pytest.mark.parametrize(
    ("redo", "again"),
    [
        ("sfx", {"sfx": 2, "animate": 1, "post": 2}),
        ("animation", {"sfx": 1, "animate": 2, "post": 2}),
        ("post_production", {"sfx": 1, "animate": 1, "post": 2}),
    ],
)
def test_a_fix_redoes_what_it_names(
    factory: Factory, redo: Any, again: dict[str, int]
) -> None:
    factory.world.answers["review_video"] = [VideoReview("fix", "look", redo)]
    factory.approve_vision()
    factory.run()

    assert factory.statuses() == DONE
    calls = factory.world.calls()
    assert {name: calls.count(f"{name}:ep-01") for name in again} == again
    assert calls.count("voice:ep-01") == 1
    assert calls.count("review_video:ep-01") == 2


@pytest.mark.parametrize("episodes", [2, 6])
def test_a_vision_of_the_wrong_length_is_an_invalid_result(
    factory: Factory, episodes: int
) -> None:
    factory.world.answers["vision"] = [Vision(episodes, "v6")]
    factory.submit()
    factory.run()

    assert f"3 to 5 episodes, not {episodes}" in only_decision(factory)
    assert factory.world.count("vision") == 1


class ClaudeWriter(FakeRoles):
    """A script writer that runs a real role, on `fake_claude.py`."""

    agent: ClaudeAgent

    def write(self, brief: EpisodeBrief) -> None:
        schema = {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
        }
        self.agent.run(SCRIPT_WRITER, "Write the script.", schema)
        super().write(brief)


def claude_writer(
    factory: Factory, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> ClaudeWriter:
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    writer = ClaudeWriter(factory.world)
    writer.agent = ClaudeAgent(
        run_role,
        data_dir=factory.data_dir,
        working_folder=factory.data_dir,
        run_id="test",
    )
    factory.roles = writer
    return writer


def answered(**fields: Any) -> dict[str, Any]:
    return run(result(structured_output=fields))


def test_two_invalid_results_are_two_attempts_and_one_escalation(
    factory: Factory, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude_writer(factory, fake, monkeypatch)
    fake.set(answered(wrong=1))
    factory.approve_vision()
    factory.run()

    assert "invalid_result" in only_decision(factory)
    assert len(fake.runs()) == 2


def test_an_invalid_result_followed_by_a_valid_one_goes_on(
    factory: Factory, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude_writer(factory, fake, monkeypatch)
    fake.set(answered(wrong=1), answered(summary="done"))
    factory.approve_vision()
    factory.run()

    assert factory.statuses() == DONE
    assert factory.open_decisions() == []
    assert len(fake.runs()) == 4  # one more than the three episodes
    assert all("--max-turns" not in call["arguments"] for call in fake.runs())


def test_an_unexpected_error_escalates_without_its_message(factory: Factory) -> None:
    factory.world.answers["write"] = [RuntimeError("token-MARKER")]
    factory.approve_vision()
    assert factory.run() is None

    reason = only_decision(factory)
    assert "RuntimeError" in reason
    assert "MARKER" not in reason
    assert "MARKER" not in str(step_runs(factory, "script")[0].result)


@pytest.mark.parametrize("unsaveable", ["\x00", "\ud800"])
def test_a_reason_the_database_cannot_hold_still_escalates(
    factory: Factory, unsaveable: str
) -> None:
    feedback = f"the kit {unsaveable}broke"
    factory.world.answers["silent_render"] = [RenderResult(False, feedback)] * 3
    factory.approve_vision()

    assert factory.run() is None
    reason = only_decision(factory)
    assert "the kit " in reason and "broke" in reason
    assert unsaveable not in reason


def test_a_design_name_the_database_cannot_hold_is_an_invalid_result(
    factory: Factory,
) -> None:
    factory.world.answers["vision"] = [Vision(3, "v6\x00")]
    factory.submit()

    assert factory.run() is None
    assert "design" in only_decision(factory)


def test_the_vision_does_not_get_what_was_said_to_the_safety_check(
    factory: Factory,
) -> None:
    factory.world.answers["safety"] = [SafetyResult(False, "a real person")]
    factory.submit()
    factory.run()
    factory.answer("request_changes", "the person is invented")
    factory.run()

    told = [
        (each["call"], each["feedback"])
        for each in factory.world.log.read()
        if each["call"] in ("safety", "vision")
    ]
    assert told == [
        ("safety", ""),
        ("safety", "the person is invented"),
        ("vision", ""),
    ]


def test_a_reason_says_what_each_answer_will_do(factory: Factory) -> None:
    factory.world.answers["write"] = [StepFailed("I cannot go on")]
    factory.approve_vision()
    factory.run()

    assert only_decision(factory) == (
        "The step failed: I cannot go on\n"
        "Approve: run the step again.\n"
        "Request changes: run the step again with your instructions.\n"
        "Reject: drop this episode and the later ones."
    )


# What an answer does that the owner could not guess, in the decision's words.


@pytest.mark.parametrize(
    ("question", "sentence"),
    [
        ("failure", "Reject: drop this episode and the later ones."),
        (
            "purchase",
            "Approve: buy that request again, which may charge you twice.",
        ),
        ("draft", "Approve: treat the draft as sent and send nothing."),
        ("video", "Approve: accept the video as it is."),
    ],
)
def test_a_decision_says_what_its_answer_does(
    factory: Factory, question: str, sentence: str
) -> None:
    _set_up(factory, question)

    assert sentence in only_decision(factory).splitlines()


def test_approving_a_video_that_failed_its_checks_says_so(factory: Factory) -> None:
    factory.world.answers["final_check:ep-02"] = [False] * 3
    factory.approve_vision()
    factory.run()

    assert (
        "Approve: send it as a draft although it failed the automatic checks."
        in only_decision(factory).splitlines()
    )


class Died(BaseException):
    """The process ends here; nothing may catch it."""


def test_a_published_episode_stays_published_when_an_answer_is_replayed(
    database: Secret, tmp_path: Path
) -> None:
    stores = KeptConnections(database)
    die_after_the_draft: list[bool] = []

    @contextmanager
    def dying() -> Iterator[Store]:
        recorded: list[bool] = []
        with stores() as store:
            record_draft = store.publications.record_draft

            def record(publication: NewPublication) -> Publication:
                recorded.append(True)
                return record_draft(publication)

            store.publications.record_draft = record  # type: ignore[method-assign]
            yield store
        # Committed, but the graph has not saved where it got to.
        if recorded and die_after_the_draft:
            die_after_the_draft.clear()
            raise Died

    factory = Factory(database, tmp_path, open_store_with=dying)
    factory.world.answers["find_draft:ep-01"] = [DraftStatus(DraftState.UNKNOWN)]
    factory.approve_vision()
    factory.run()
    factory.answer("approve")
    die_after_the_draft.append(True)
    with pytest.raises(Died):
        factory.run()
    confirmation = StorePublishConfirmation(factory.open_store)
    (draft,) = confirmation.list_unconfirmed()
    confirmation.confirm(draft.publication_id)

    assert factory.run() is None

    assert factory.statuses() == (
        "started",
        "finished",
        ["published", "draft_sent", "draft_sent"],
    )


def test_a_lost_database_stops_the_run_and_the_step_is_resumed(
    database: Secret, tmp_path: Path
) -> None:
    factory = Factory(database, tmp_path, open_store_with=partial(open_store, database))

    def lose_the_connections(event: str, episode: str) -> None:
        if event == "end:review_script" and episode == "ep-01":
            factory.world.hook = lambda event, episode: None
            with psycopg.connect(database.get_secret_value(), autocommit=True) as own:
                own.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE "
                    "datname = current_database() AND pid <> pg_backend_pid()"
                )

    factory.approve_vision()
    factory.world.hook = lose_the_connections
    with pytest.raises(StorageError) as stopped:
        factory.run()

    assert database.get_secret_value() not in "".join(
        traceback.format_exception(stopped.value)
    )
    assert factory.open_decisions() == []
    assert factory.run() is None
    assert factory.statuses() == DONE


def test_a_saver_that_cannot_connect_shows_no_secret() -> None:
    address = "postgresql://owner:Sup3rSecret@127.0.0.1:1/factory"
    with pytest.raises(StorageError) as error, open_saver(Secret(address)):
        pass
    shown = "".join(traceback.format_exception(error.value))
    assert "Sup3rSecret" not in shown
    assert address not in shown


# Waiting for the plan


@pytest.mark.parametrize(
    ("resets_at", "waits"),
    [
        (START + timedelta(hours=2), timedelta(hours=2)),
        (None, timedelta(minutes=30)),
        (START - timedelta(hours=1), timedelta(minutes=30)),
    ],
)
def test_a_plan_limit_waits_and_resumes_the_same_round(
    factory: Factory, resets_at: Any, waits: timedelta
) -> None:
    factory.world.answers["write"] = [PlanReached("limit", resets_at, None)]
    factory.approve_vision()

    assert factory.run() == START + waits
    (waiting,) = step_runs(factory, "script")
    assert (waiting.status, waiting.round) == ("waiting", 1)
    assert waiting.waits_until == START + waits

    calls = factory.world.calls()
    factory.clock.advance(waits.total_seconds() - 1)
    assert factory.run() == START + waits
    assert factory.world.calls() == calls

    factory.clock.advance(1)
    assert factory.run() is None
    assert factory.statuses() == DONE
    rounds = [
        run.round
        for run in step_runs(factory, "script")
        if run.episode_id == waiting.episode_id
    ]
    assert rounds == [1]


def test_the_configured_wait_is_used(factory: Factory) -> None:
    factory.world.answers["safety"] = [PlanReached("limit", None, None)]
    factory.submit()
    pipeline = factory.pipeline(plan_wait=timedelta(minutes=5))

    assert pipeline.run() == START + timedelta(minutes=5)


def test_a_draft_is_still_sent_during_a_plan_wait(factory: Factory) -> None:
    factory.world.answers["send_draft"] = [StepFailed("Postiz is down")]
    factory.clock.advance(18 * 3600)  # the calendar's hour
    factory.approve_vision()
    factory.run()
    until = factory.clock() + timedelta(hours=1)
    factory.world.answers["write"] = [PlanReached("limit", until, None)]
    factory.submit("owl")
    factory.run()
    factory.answer(about="owl")
    assert factory.run() == until  # owl's script waits for the plan
    calls = factory.world.calls()

    factory.answer(about="fox")  # send the draft again
    assert factory.run() == until

    assert factory.statuses()[2][0] == "draft_sent"
    assert factory.world.calls()[len(calls) :] == [
        "find_draft:ep-01",
        "send_draft:ep-01",
    ]


# Paid voice and drafts


def unknown_purchase(factory: Factory, episode: str) -> None:
    factory.world.purchases.add(
        {"take": f"fox/{episode}/1", "request": "old#1", "state": "sent"}
    )


def test_an_unknown_purchase_buys_nothing_until_the_owner_allows_it(
    factory: Factory,
) -> None:
    unknown_purchase(factory, "ep-01")
    factory.approve_vision()
    factory.run()
    factory.run()

    assert "may or may not have been paid for" in only_decision(factory)
    assert len(factory.world.purchases.read()) == 1

    factory.answer()
    factory.run()
    assert factory.statuses() == DONE


# The owner's answers


def _set_up(factory: Factory, question: str) -> None:
    """Take the line to the named question, about episode 2 where it has one."""
    queue = factory.world.answers
    if question == "safety":
        queue["safety"] = [SafetyResult(False, "a real person")]
    elif question == "script":
        queue["review_script:ep-02"] = [REVISE] * 3
    elif question == "take":
        queue["judge_take:ep-02"] = ["noisy", "noisy"]
    elif question == "video":
        queue["review_video:ep-02"] = [FIX] * 3
    elif question == "purchase":
        unknown_purchase(factory, "ep-02")
    elif question == "draft":
        queue["find_draft:ep-02"] = [DraftStatus(DraftState.UNKNOWN)]
    elif question == "failure":
        queue["write:ep-02"] = [StepFailed("I cannot go on")]
    factory.submit()
    factory.run()
    if question not in ("safety", "vision"):
        factory.answer()
        factory.run()


@pytest.mark.parametrize(
    ("question", "answer", "next_call", "statuses"),
    [
        ("safety", "approve", "vision", ("started", "vision", [])),
        ("safety", "request_changes", "safety", ("started", "vision", [])),
        ("safety", "reject", None, ("dropped", None, [])),
        ("vision", "approve", "write:ep-01", DONE),
        ("vision", "request_changes", "vision", ("started", "vision", [])),
        ("vision", "reject", None, ("started", "dropped", [])),
        ("script", "approve", "voice:ep-02", DONE),
        ("script", "request_changes", "write:ep-02", DONE),
        ("script", "reject", None, DROPPED_FROM_2),
        ("take", "approve", "sfx:ep-02", DONE),
        ("take", "request_changes", "revise_lines:ep-02", DONE),
        ("take", "reject", None, DROPPED_FROM_2),
        ("video", "approve", "find_draft:ep-02", DONE),
        ("video", "request_changes", "sfx:ep-02", DONE),
        ("video", "reject", None, DROPPED_FROM_2),
        ("purchase", "approve", "voice:ep-02", DONE),
        ("purchase", "request_changes", "voice:ep-02", None),
        ("purchase", "reject", None, DROPPED_FROM_2),
        ("draft", "approve", "write:ep-03", DONE),
        ("draft", "request_changes", "send_draft:ep-02", DONE),
        ("draft", "reject", None, DROPPED_FROM_2),
        ("failure", "approve", "write:ep-02", DONE),
        ("failure", "request_changes", "write:ep-02", DONE),
        ("failure", "reject", None, DROPPED_FROM_2),
    ],
)
def test_an_answer(
    factory: Factory,
    question: str,
    answer: Verdict,
    next_call: str | None,
    statuses: tuple[str, str | None, list[str]] | None,
) -> None:
    _set_up(factory, question)
    before = len(factory.world.calls())

    factory.answer(answer, "do it differently")
    factory.run()

    calls = factory.world.calls()[before:]
    if next_call is None:
        assert calls == []
    else:
        # SFX and animation start together, in either order.
        first = max(calls[:2]) if next_call.startswith("sfx") else calls[0]
        assert first == next_call
    if statuses is None:  # the purchase is still unknown, so it is asked again
        assert factory.statuses()[2][1] == "production"
        assert "may or may not" in only_decision(factory)
        assert len(factory.world.purchases.read()) == 3
    else:
        assert factory.statuses() == statuses
    if answer == "request_changes" and next_call and next_call != "send_draft:ep-02":
        logged = factory.world.log.read()[before]
        assert logged.get("feedback", "do it differently") == "do it differently"


def test_what_an_answer_changes_in_the_next_round(factory: Factory) -> None:
    factory.world.answers["judge_take"] = ["noisy", "noisy"]
    factory.approve_vision()
    factory.run()
    factory.answer("request_changes", "slower")
    factory.run()

    takes = [
        each["take"]
        for each in factory.world.log.read()
        if each["call"] == "voice" and each["episode"] == "ep-01"
    ]
    assert takes == [1, 2, 3]


def test_a_new_set_of_script_rounds_has_three(factory: Factory) -> None:
    factory.world.answers["review_script"] = [REVISE] * 6
    factory.approve_vision()
    factory.run()
    factory.answer("request_changes", "shorter")
    factory.run()

    assert factory.world.count("write") == 6
    assert "not approved in 3 rounds" in only_decision(factory)


def test_approve_allows_one_more_purchase_and_no_later_one(factory: Factory) -> None:
    unknown_purchase(factory, "ep-01")
    factory.world.answers["voice"] = []
    factory.approve_vision()
    factory.run()
    factory.answer()

    def fail_after_sending(event: str, episode: str) -> None:
        if event == "sent:voice":
            factory.world.hook = lambda event, episode: None
            raise StepFailed("the connection broke")

    factory.world.hook = fail_after_sending
    factory.run()
    factory.answer()  # the failure: run the step again
    factory.run()

    assert "may or may not have been paid for" in only_decision(factory)
    assert [e["state"] for e in factory.world.purchases.read()] == ["sent", "sent"]


@pytest.mark.parametrize(
    ("call", "statuses"),
    [("safety", ("dropped", None, [])), ("vision", ("started", "dropped", []))],
)
def test_rejecting_a_failure_before_any_episode_drops_the_work(
    factory: Factory, call: str, statuses: tuple[str, str | None, list[str]]
) -> None:
    factory.world.answers[call] = [StepFailed("no")]
    factory.submit()
    factory.run()
    factory.answer("reject")
    factory.run()

    assert factory.statuses() == statuses


def test_a_serial_with_no_episode_left_is_dropped(factory: Factory) -> None:
    factory.world.answers["write"] = [StepFailed("no")]
    factory.approve_vision()
    factory.run()
    factory.answer("reject")
    factory.run()

    assert factory.statuses() == ("started", "dropped", ["dropped"] * 3)


def test_a_late_answer_about_a_dropped_serial_changes_nothing(
    factory: Factory,
) -> None:
    factory.submit()
    factory.run()
    with factory.open_store() as store:
        serial = store.serials.get_by_slug("fox")
        assert serial is not None
        store.serials.change_status(serial.id, "dropped")
    calls = factory.world.calls()

    factory.answer()
    assert factory.run() is None

    assert factory.statuses() == ("started", "dropped", [])
    assert factory.world.calls() == calls


def test_a_step_run_opens_one_decision(factory: Factory) -> None:
    factory.submit()
    factory.run()
    (opened,) = factory.open_decisions()
    again = factory.decisions.open(opened)
    factory.decisions.answer(opened.id, Answer(answer="approve", answered_via="ui"))

    assert again == opened
    assert factory.decisions.open(opened).id == opened.id


# Choosing work


def test_an_escalation_pauses_its_episode_and_the_later_ones(
    factory: Factory,
) -> None:
    factory.world.answers["write:ep-02"] = [StepFailed("no")]
    factory.approve_vision()
    factory.run()
    assert factory.statuses()[2] == ["draft_sent", "production", "pending"]

    until = factory.clock() + timedelta(hours=1)
    factory.world.answers["write:ep-01"] = [PlanReached("limit", until, None)]
    factory.submit("owl")
    factory.run()  # a second serial may start
    factory.answer(about="owl")
    assert factory.run() == until  # owl's first episode is in progress
    factory.answer(about="fox")
    factory.clock.advance(3600)
    before = len(factory.world.calls())
    factory.run()

    # Both have an episode in progress: the older serial goes first.
    assert factory.world.calls()[before] == "write:ep-02"
    assert factory.statuses() == DONE
    assert factory.statuses("owl")[1] == "finished"


def test_a_new_idea_waits_for_the_open_serial(factory: Factory) -> None:
    factory.submit()
    factory.submit("owl")
    factory.run()

    # The vision awaits approval: its serial is open and not paused.
    assert factory.world.calls() == ["safety", "vision"]
    assert factory.statuses("owl") == ("inbox", None, [])


def test_ideas_are_taken_oldest_first_and_one_asking_holds_back_none(
    factory: Factory,
) -> None:
    factory.world.answers["safety"] = [SafetyResult(False, "no")]
    factory.submit("zebra")
    factory.submit("ant")
    factory.run()

    ideas = [each.get("call") for each in factory.world.log.read()]
    assert ideas == ["safety", "safety", "vision"]
    assert factory.statuses("zebra") == ("inbox", None, [])
    assert factory.statuses("ant") == ("started", "vision", [])


def test_the_priority_of_work() -> None:
    episode = Candidate(3, Level.EPISODE_IN_PROGRESS, 3)
    following = Candidate(1, Level.NEXT_EPISODE, 1)
    vision = Candidate(2, Level.NEW_VISION, 2)
    older_vision = Candidate(4, Level.NEW_VISION, 1)

    assert choose([vision, following, episode]) == episode
    assert choose([vision, following]) == following
    assert choose([vision, older_vision]) == older_vision
    researchers = Candidate(5, Level.NEW_VISION, 0, from_researcher=True)
    assert choose([researchers, vision]) == vision
    assert choose([researchers, vision, episode]) == episode
    assert choose([]) is None


def test_two_threads_never_render_at_once(tmp_path: Path) -> None:
    running: list[str] = []
    most: list[int] = []

    class Slow:
        def render(
            self, paths: EpisodePaths, design: Design, name: str
        ) -> RenderResult:
            running.append(name)
            most.append(len(running))
            other_started.wait(timeout=0.3)
            other_started.set()
            running.remove(name)
            return RenderResult(True)

        def discard(self, paths: EpisodePaths, name: str) -> None:
            pass

    other_started = threading.Event()
    paths = EpisodePaths(tmp_path, "fox", "ep-01")
    design = Design(tmp_path, ("render",))
    threads = [
        threading.Thread(
            target=ExclusiveRenderer(Slow()).render, args=(paths, design, name)
        )
        for name in ("silent", "final")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert most == [1, 1]


# Ideas and privacy


def test_submitting_an_idea_again_changes_nothing(factory: Factory) -> None:
    pipeline = factory.pipeline()
    pipeline.submit("fox", "a fox")
    pipeline.submit("fox", "a fox")

    with factory.open_store() as store:
        assert [idea.path for idea in store.ideas.list_all()] == ["memory/ideas/fox.md"]
    ideas = factory.data_dir / "memory" / "ideas"
    assert [path.name for path in ideas.iterdir()] == ["fox.md"]

    with pytest.raises(IdeaConflict):
        pipeline.submit("fox", "another fox")
    assert (ideas / "fox.md").read_text(encoding="utf-8") == "a fox"


def test_other_text_is_refused_also_when_the_ideas_file_is_gone(
    factory: Factory,
) -> None:
    pipeline = factory.pipeline()
    pipeline.submit("fox", "a fox")
    file = factory.data_dir / "memory" / "ideas" / "fox.md"
    file.unlink()

    with pytest.raises(IdeaConflict):
        pipeline.submit("fox", "another fox")

    assert not file.exists()


def test_a_file_of_the_owners_is_not_overwritten(factory: Factory) -> None:
    ideas = factory.data_dir / "memory" / "ideas"
    ideas.mkdir(parents=True)
    (ideas / "fox.md").write_bytes(b"mine")

    with pytest.raises(IdeaConflict):
        factory.pipeline().submit("fox", "a fox")

    assert (ideas / "fox.md").read_bytes() == b"mine"
    with factory.open_store() as store:
        assert store.ideas.list_all() == []


@pytest.mark.parametrize(("slug", "text"), [("../fox", "a"), ("Fox", "a"), ("f", " ")])
def test_an_idea_that_cannot_be_used_is_refused(
    factory: Factory, slug: str, text: str
) -> None:
    with pytest.raises(ValueError, match="slug|blank"):
        factory.pipeline().submit(slug, text)


def test_nothing_is_traced(factory: Factory, monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[object] = []

    def record(*args: object, **kwargs: object) -> None:
        requests.append(args)
        raise OSError("no network in tests")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, record)
    monkeypatch.setattr(socket, "getaddrinfo", record)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "dummy-key")
    langsmith_utils.get_env_var.cache_clear()  # type: ignore[attr-defined]
    # Asked inside every fake call, also in the threads of SFX and animation.
    traced: dict[str, bool] = {}

    def note(event: str, episode: str) -> None:
        if event.startswith("start:"):
            name = event.removeprefix("start:")
            traced[name] = traced.get(name, False) or bool(tracing_is_enabled())

    factory.world.hook = note
    try:
        factory.approve_vision()
        factory.run()
        # Traces are sent from a background thread.
        for thread in threading.enumerate():
            if "langsmith" in thread.name.lower():
                thread.join(timeout=5)
        threading.Event().wait(1)
    finally:
        langsmith_utils.get_env_var.cache_clear()  # type: ignore[attr-defined]

    assert factory.statuses() == DONE
    assert {"sfx", "animate", "silent_render", "silent_check"} <= set(traced)
    assert [name for name, on in traced.items() if on] == []
    assert requests == []


def test_a_planted_checkpoint_runs_no_code(factory: Factory, tmp_path: Path) -> None:
    factory.submit()
    factory.run()
    marker = tmp_path / "executed"
    # A stored value that says: call os.mkdir with this path.
    call = ormsgpack.packb(("os", "mkdir", str(marker)))
    payload = ormsgpack.packb(ormsgpack.Ext(EXT_CONSTRUCTOR_SINGLE_ARG, call))
    permissive = JsonPlusSerializer(allowed_msgpack_modules=True)
    permissive.loads_typed(("msgpack", payload))
    assert marker.is_dir(), "the payload does nothing, so the test proves nothing"
    marker.rmdir()
    with psycopg.connect(factory.database.get_secret_value()) as connection:
        planted = connection.execute(
            "UPDATE checkpoint_blobs SET type = 'msgpack', blob = %s", [payload]
        ).rowcount
    assert planted > 0

    with open_saver(factory.database) as saver:
        assert list(saver.list(None))

    assert not marker.exists()
