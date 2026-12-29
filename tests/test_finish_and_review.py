"""The post-producer and the director's final review in the pipeline."""

from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fakes import Fake, result, run
from pipeline_fakes import Factory, FakeRoles

from content_factory import agent_run
from content_factory.agent_run import run_role
from content_factory.pipeline.director import RoleDirector
from content_factory.pipeline.ports import (
    MAX_CAPTION_LENGTH,
    EpisodeBrief,
    VideoReview,
)
from content_factory.pipeline.post_producer import RolePostProducer
from content_factory.production.claude_agent import ClaudeAgent
from content_factory.production.designs import DesignFolders
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import StepFailed
from content_factory.settings import Secret
from content_factory.video_check import EXPECTED

POLICY = "An invented rule: no stories about kites."
CHANGE_NOTHING = "Change no files."
EARLIER = "Feedback of the round before. Check whether it has been met:"


class RealFinishingRoles(FakeRoles):
    """The real post-producer and video review on `fake_claude.py`; the rest fake."""

    producer: RolePostProducer
    director: RoleDirector

    def finish(self, brief: EpisodeBrief) -> None:
        self.world.call("post", brief.paths.episode_id)
        self.producer.finish(brief)

    def review_video(self, brief: EpisodeBrief) -> VideoReview:
        self.world.call("review_video", brief.paths.episode_id)
        return self.director.review_video(brief)


def real_agents(data_dir: Path) -> Any:
    return partial(ClaudeAgent, run_role, data_dir=data_dir)


def write_policy(data_dir: Path, text: str = POLICY) -> None:
    policy = data_dir / "policy" / "content.md"
    policy.parent.mkdir(parents=True, exist_ok=True)
    policy.write_text(text, encoding="utf-8")


@pytest.fixture
def factory(
    database: Secret, tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> Factory:
    factory = Factory(database, tmp_path)
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    agents = real_agents(factory.data_dir)
    roles = RealFinishingRoles(factory.world)
    roles.producer = RolePostProducer(agents)
    roles.director = RoleDirector(agents, DesignFolders(factory.data_dir))
    factory.roles = roles
    write_policy(factory.data_dir)
    return factory


def finished(caption: str | None = "A fox finds a door. #fox") -> dict[str, Any]:
    """A post-producer's run; None writes no post.md."""
    writes = {} if caption is None else {"episodes/ep-01/post.md": caption}
    return run(result(structured_output={"summary": "finished"}), writes=writes)


def finished_in(episode: str) -> dict[str, Any]:
    writes = {f"episodes/{episode}/post.md": "A fox. #fox"}
    return run(result(structured_output={"summary": "finished"}), writes=writes)


def reviewed(decision: str = "approve", notes: str = "", **redo: str) -> dict[str, Any]:
    answer = {"decision": decision, "notes": notes, **redo}
    return run(result(structured_output=answer))


def returned(redo: str = "animation", notes: str = "The fox is blue.") -> Any:
    return reviewed("fix", notes, redo=redo)


def tasks_of(fake: Fake, role: str) -> list[str]:
    return [
        each["stdin"] for each in fake.runs() if f"# {role}" in each["instructions"]
    ]


def run_episode_one(factory: Factory) -> None:
    factory.world.answers["write:ep-02"] = [StepFailed("enough")]
    factory.approve_vision()
    factory.run()


def counts(factory: Factory, *names: str) -> dict[str, int]:
    calls = factory.world.calls()
    return {name: calls.count(f"{name}:ep-01") for name in names}


def reasons(factory: Factory) -> list[str]:
    return [each.reason for each in factory.open_decisions()]


def paths_of(factory: Factory) -> EpisodePaths:
    return EpisodePaths(factory.data_dir, "fox", "ep-01")


def test_a_finished_and_approved_episode_goes_on_to_publishing(
    factory: Factory, fake: Fake
) -> None:
    episodes = ("ep-01", "ep-02", "ep-03")
    fake.set(*(each for ep in episodes for each in (finished_in(ep), reviewed())))
    factory.approve_vision()
    factory.run()

    assert factory.statuses() == ("started", "finished", ["draft_sent"] * 3)
    assert counts(
        factory, "post", "final_render", "final_check", "review_video", "send_draft"
    ) == dict.fromkeys(
        ["post", "final_render", "final_check", "review_video", "send_draft"], 1
    )


def test_the_post_producers_task(factory: Factory, fake: Fake) -> None:
    fake.set(finished(), reviewed())
    run_episode_one(factory)

    (task,) = tasks_of(fake, "Post-producer")
    paths = paths_of(factory)
    for path in (
        paths.script,
        paths.sfx_cues,
        factory.data_dir / "designs" / "v6" / "DESIGN.md",
        paths.policy,
        paths.playbook,
        paths.post,
        paths.check_folder / "report.json",
    ):
        assert str(path) in task
    assert EXPECTED["loudness"] in task and EXPECTED["clipping"] in task
    assert str(MAX_CAPTION_LENGTH) in task
    assert "Feedback to act on" not in task and POLICY not in task


@pytest.mark.parametrize("caption", [None, " \n"])
def test_no_post_md_fails_before_the_final_render(
    factory: Factory, fake: Fake, caption: str | None
) -> None:
    fake.set(finished(caption))
    factory.approve_vision()
    factory.run()

    (reason,) = reasons(factory)
    assert "post.md" in reason
    assert factory.world.count("final_render") == 0


def test_a_failed_check_goes_back_to_the_post_producer(
    factory: Factory, fake: Fake
) -> None:
    fake.set(finished(), finished(), reviewed())
    factory.world.answers["final_check"] = [False]
    run_episode_one(factory)

    first, second = tasks_of(fake, "Post-producer")
    assert "loudness: Quiet." not in first and "loudness: Quiet." in second
    assert "Change only what it needs" in second
    assert counts(factory, "sfx", "animate", "post") == {
        "sfx": 1,
        "animate": 1,
        "post": 2,
    }


@pytest.mark.parametrize(
    ("redo", "call", "again"),
    [
        ("sfx", "sfx", {"sfx": 2, "animate": 1}),
        ("animation", "animate", {"sfx": 1, "animate": 2}),
        ("post_production", None, {"sfx": 1, "animate": 1}),
    ],
)
def test_a_returned_video_redoes_what_the_fix_names(
    factory: Factory,
    fake: Fake,
    redo: str,
    call: str | None,
    again: dict[str, int],
) -> None:
    fake.set(finished(), returned(redo), finished(), reviewed())
    run_episode_one(factory)

    repeated = ["post", "final_render", "final_check", "review_video"]
    assert counts(factory, "sfx", "animate", *repeated) == again | dict.fromkeys(
        repeated, 2
    )
    assert factory.world.count("voice") == 1
    assert "The fox is blue." in tasks_of(fake, "Post-producer")[1]
    if call is not None:
        told = [
            each["feedback"]
            for each in factory.world.log.read()
            if each["call"] == call and each["episode"] == "ep-01"
        ]
        assert told[-1] == "The fox is blue."


@pytest.mark.parametrize("failed_checks", [[], [False]])
def test_the_third_fault_asks_once_and_starts_no_round(
    factory: Factory, fake: Fake, failed_checks: list[bool]
) -> None:
    # A failed check has no review, and it shares the counter with returned videos.
    reviews = 3 - len(failed_checks)
    runs = [finished()] * len(failed_checks)
    runs += [finished(), returned("post_production")] * reviews
    fake.set(*runs)
    factory.world.answers["final_check"] = list(failed_checks)
    factory.approve_vision()
    factory.run()

    (reason,) = reasons(factory)
    assert "All 2 fix rounds are used up" in reason
    assert counts(factory, "post", "final_render", "review_video") == {
        "post": 3,
        "final_render": 3,
        "review_video": reviews,
    }


def test_a_doubt_asks_at_once(factory: Factory, fake: Fake) -> None:
    fake.set(finished(), reviewed("doubt", "The voice is wrong.", redo="sfx"))
    factory.approve_vision()
    factory.run()

    (reason,) = reasons(factory)
    assert reason.startswith("The director doubts the video: The voice is wrong.")
    assert counts(factory, "sfx", "post") == {"sfx": 1, "post": 1}


@pytest.mark.parametrize(
    ("review", "told"),
    [
        (reviewed("fix", "  ", redo="sfx"), "answered fix, not why"),
        (reviewed("doubt", ""), "answered doubt, not why"),
        (reviewed("fix", "The fox is blue."), "answered fix, not what to redo"),
    ],
)
def test_an_invalid_review_is_a_failed_step(
    factory: Factory, fake: Fake, review: dict[str, Any], told: str
) -> None:
    fake.set(finished(), review)
    factory.approve_vision()
    factory.run()

    (reason,) = reasons(factory)
    assert reason.startswith("The step failed:") and told in reason
    assert counts(factory, "sfx", "post", "send_draft") == {
        "sfx": 1,
        "post": 1,
        "send_draft": 0,
    }


def test_the_directors_task(factory: Factory, fake: Fake) -> None:
    fake.set(finished(), returned("post_production"), finished(), reviewed())
    run_episode_one(factory)

    first, second = tasks_of(fake, "Director")
    paths = paths_of(factory)
    for path in (
        paths.script,
        paths.check_folder / "frames",
        paths.video,
        paths.check_folder / "report.json",
        paths.post,
        factory.data_dir / "designs" / "v6" / "DESIGN.md",
        paths.policy,
    ):
        assert str(path) in first
    assert "shot-NN-K.jpg" in first and CHANGE_NOTHING in first
    assert EARLIER not in first and POLICY not in first
    assert f"{EARLIER}\nThe fox is blue." in second


def finish_with(agents: Any, brief: EpisodeBrief) -> None:
    RolePostProducer(agents).finish(brief)


def review_with(agents: Any, brief: EpisodeBrief) -> None:
    RoleDirector(agents, DesignFolders(brief.paths.data_dir)).review_video(brief)


@pytest.mark.parametrize("role", [finish_with, review_with])
@pytest.mark.parametrize("policy", [None, "  \n"])
def test_without_a_content_policy_no_agent_starts(
    fake: Fake,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role: Any,
    policy: str | None,
) -> None:
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    paths = EpisodePaths(tmp_path / "data", "fox", "ep-01")
    if policy is not None:
        write_policy(paths.data_dir, policy)
    design = Design(paths.data_dir / "designs" / "v6", ("render",))

    with pytest.raises(StepFailed, match="policy/content.md"):
        role(real_agents(paths.data_dir), EpisodeBrief(paths, design, ""))

    assert fake.runs() == []
