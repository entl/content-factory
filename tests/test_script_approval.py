"""The script writer, the script's checks, the director's review and the bible."""

import json
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fakes import Fake, result, run
from pipeline_fakes import Factory, FakeRoles, FakeVoice, lines_text
from test_voice import Answer, take, vo
from test_voice import Fake as ElevenLabs

from content_factory import agent_run, elevenlabs
from content_factory.agent_run import run_role
from content_factory.pipeline.bible import Bibles
from content_factory.pipeline.director import RoleDirector
from content_factory.pipeline.ports import EpisodeBrief, ScriptReview
from content_factory.pipeline.script_checks import ScriptChecks
from content_factory.pipeline.script_writer import RoleScriptWriter
from content_factory.pipeline.voice_list import SerialCasting
from content_factory.production.claude_agent import ClaudeAgent
from content_factory.production.designs import DesignFolders
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import InvalidAgentResult, StepFailed
from content_factory.settings import Secret
from content_factory.voice import Quote, quote_voice, voice

LIMIT = 20  # credits of one take


class PricedVoice(FakeVoice):
    """Buys like the fake, and prices as `voice` really does."""

    def price(self, paths: EpisodePaths) -> Quote:
        return quote_voice(paths.slug, paths.episode_id)


class RealScriptRoles(FakeRoles):
    """The real script writer and script review on `fake_claude.py`; the rest fake."""

    writer: RoleScriptWriter
    director: RoleDirector

    def write(self, brief: EpisodeBrief) -> None:
        self.world.call("write", brief.paths.episode_id)
        self.writer.write(brief)

    def review_script(self, brief: EpisodeBrief) -> ScriptReview:
        return self.director.review_script(brief)


class Died(BaseException):
    """The process ends here; nothing may catch it."""


class DiesBeforeWriting(Bibles):
    died = False

    def add_episode(self, paths: EpisodePaths, number: int) -> None:
        if not self.died:
            self.died = True
            raise Died
        super().add_episode(paths, number)


@pytest.fixture
def factory(
    database: Secret, tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> Factory:
    factory = Factory(database, tmp_path)
    data_dir = factory.data_dir
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "invented-key")
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "100000")
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", str(LIMIT))
    agents = partial(ClaudeAgent, run_role, data_dir=data_dir)
    roles = RealScriptRoles(factory.world)
    roles.writer = RoleScriptWriter(agents, LIMIT, SerialCasting(data_dir))
    roles.director = RoleDirector(agents, DesignFolders(data_dir))
    factory.roles = roles
    factory.voice = PricedVoice(factory.world)
    policy = data_dir / "policy" / "content.md"
    policy.parent.mkdir()
    policy.write_text("An invented rule: no stories about kites.", encoding="utf-8")
    return factory


def written(
    *,
    script: str | None = "The shot table.",
    lines: str | None = None,
    section: str | None = "- The fox finds a door.",
) -> dict[str, Any]:
    """A script writer's run; None leaves that file alone."""
    files = {
        "script.md": script,
        "lines.json": lines_text("Hello.") if lines is None else lines,
        "bible-section.md": section,
    }
    writes = {name: text for name, text in files.items() if text is not None}
    return run(result(structured_output={"summary": "written"}), writes=writes)


def reviewed(decision: str = "approve", feedback: str = "") -> dict[str, Any]:
    answer = {"decision": decision, "feedback": feedback}
    return run(result(structured_output=answer))


def runs_of(fake: Fake, role: str) -> list[dict[str, Any]]:
    return [each for each in fake.runs() if f"# {role}" in each["instructions"]]


def writers(fake: Fake) -> list[dict[str, Any]]:
    return runs_of(fake, "Script writer")


def directors(fake: Fake) -> list[dict[str, Any]]:
    return runs_of(fake, "Director")


def paths_of(factory: Factory, episode: str = "ep-01") -> EpisodePaths:
    return EpisodePaths(factory.data_dir, "fox", episode)


def bible(factory: Factory) -> str:
    return paths_of(factory).bible.read_bytes().decode()


def block(number: int, text: str = "- The fox finds a door.") -> str:
    return f"## Established in episode {number}\n\n{text}\n"


def only_reason(factory: Factory) -> str:
    (decision,) = factory.open_decisions()
    return decision.reason


def stop_before(factory: Factory, call: str) -> None:
    """End the run with a question at the first start of this call."""

    def fail(event: str, episode: str) -> None:
        if event == f"start:{call}":
            factory.world.hook = lambda event, episode: None
            raise StepFailed("enough")

    factory.world.hook = fail


def original_bible(factory: Factory) -> str:
    """Approve the vision; the bible it leads to, before any episode's section."""
    factory.approve_vision()
    # The next run would write it; writing it now changes nothing in that run.
    Bibles(factory.data_dir).keep("fox", 3, "v6", "v6")
    return bible(factory)


# Approval and the bible


def test_a_first_round_approval_adds_the_section(factory: Factory, fake: Fake) -> None:
    fake.set(written(section="\n- The fox finds a door.\n\n"), reviewed())
    original = original_bible(factory)
    stop_before(factory, "judge_take")

    factory.run()

    assert (len(writers(fake)), len(directors(fake))) == (1, 1)
    assert factory.world.count("voice") == 1
    assert bible(factory) == original + "\n" + block(1)


def test_every_accepted_episode_adds_its_section_in_order(
    factory: Factory, fake: Fake
) -> None:
    fake.set(
        written(section="first"),
        reviewed(),
        written(section="second"),
        reviewed(),
        written(section="third"),
        reviewed(),
    )
    original = original_bible(factory)
    before_the_second: list[str] = []

    def keep_the_bible(event: str, episode: str) -> None:
        if event == "start:voice" and episode == "ep-01":
            before_the_second.append(bible(factory))

    factory.world.hook = keep_the_bible
    factory.run()

    sections = [block(1, "first"), block(2, "second"), block(3, "third")]
    assert bible(factory) == "\n".join([original, *sections])
    assert bible(factory).startswith(before_the_second[0])


def test_a_retake_adds_no_second_section_and_needs_no_file(
    factory: Factory, fake: Fake
) -> None:
    fake.set(written(), reviewed())
    original = original_bible(factory)
    factory.world.answers["judge_take"] = ["noisy"]

    def lose_the_section(event: str, episode: str) -> None:
        if event == "start:judge_take":
            paths_of(factory).bible_section.unlink(missing_ok=True)
        if event == "start:sfx":
            raise StepFailed("enough")

    factory.world.hook = lose_the_section
    factory.run()

    assert factory.world.count("voice") == 2
    assert bible(factory) == original + "\n" + block(1)


def test_a_voice_step_that_runs_again_adds_no_second_section(
    factory: Factory, fake: Fake
) -> None:
    fake.set(written(), reviewed())
    original = original_bible(factory)
    factory.world.answers["judge_take"] = [StepFailed("no ears")]
    factory.run()
    factory.answer()
    stop_before(factory, "sfx")

    factory.run()

    assert factory.world.count("voice") == 2
    assert bible(factory) == original + "\n" + block(1)


def test_a_crash_after_the_bible_is_written_adds_one_section(
    factory: Factory, fake: Fake
) -> None:
    fake.set(written(), reviewed())
    original = original_bible(factory)

    def die(event: str, episode: str) -> None:
        if event == "start:voice":
            factory.world.hook = lambda event, episode: None
            raise Died

    factory.world.hook = die
    with pytest.raises(Died):
        factory.run()
    assert bible(factory) == original + "\n" + block(1)
    stop_before(factory, "judge_take")

    factory.run()

    assert bible(factory) == original + "\n" + block(1)


def test_a_crash_before_the_bible_is_written_adds_one_section(
    factory: Factory, fake: Fake
) -> None:
    fake.set(written(), reviewed())
    original = original_bible(factory)
    bibles = DiesBeforeWriting(factory.data_dir)
    services = factory.pipeline_services(bibles=bibles)
    with pytest.raises(Died):
        factory.pipeline(services=services).run()
    assert bible(factory) == original
    stop_before(factory, "judge_take")

    factory.pipeline(services=services).run()

    assert bible(factory) == original + "\n" + block(1)


# Failed checks


def test_a_take_over_the_limit_runs_no_director_and_buys_nothing(
    factory: Factory, fake: Fake
) -> None:
    fake.set(written(lines=lines_text("a" * (LIMIT + 1))), written(), reviewed())
    factory.approve_vision()
    stop_before(factory, "voice")

    factory.run()

    second = writers(fake)[1]["stdin"]
    assert f"the take needs {LIMIT + 1} credits" in second
    assert f"the limit of {LIMIT}" in second
    assert len(directors(fake)) == 1
    assert fake.runs().index(directors(fake)[0]) == 2
    assert factory.world.purchases.read() == []


def test_a_take_at_the_limit_reaches_the_director(factory: Factory, fake: Fake) -> None:
    fake.set(written(lines=lines_text("a" * LIMIT)), reviewed())
    factory.approve_vision()
    stop_before(factory, "voice")

    factory.run()

    assert (len(writers(fake)), len(directors(fake))) == (1, 1)


def test_the_price_is_the_one_voice_would_charge(
    factory: Factory, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = paths_of(factory)
    paths.episode.mkdir(parents=True)
    paths.script.write_text("The shot table.", encoding="utf-8")
    paths.bible_section.write_text("A fox.", encoding="utf-8")
    paths.bible.write_text("## Voices\n\n- Narrator: teller\n", encoding="utf-8")
    listed = {"teller": {"id": "fakeVoiceNarrator"}}
    paths.voice_list.write_text(json.dumps(listed), encoding="utf-8")
    # The bought row cost 1 credit, not the 8 its length would suggest.
    service = ElevenLabs(answers=[Answer(cost="1")])
    monkeypatch.setattr(elevenlabs, "HTTPSConnection", service)
    paths.lines.write_text(json.dumps(take(vo("bought a"))), encoding="utf-8")
    voice("fox", "ep-01", resend=False)
    paths.lines.write_text(
        json.dumps(take(vo("bought a"), vo("new"))), encoding="utf-8"
    )
    quote = quote_voice("fox", "ep-01")
    assert (quote.take_credits, len(quote.to_buy)) == (4, 1)
    checks = ScriptChecks(PricedVoice(factory.world), SerialCasting(factory.data_dir))

    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", str(quote.take_credits))
    assert checks.problem(paths) is None
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", str(quote.take_credits - 1))
    problem = checks.problem(paths)

    assert problem is not None
    assert f"needs {quote.take_credits} credits" in problem
    assert len(service.sent) == 1


@pytest.mark.parametrize(
    ("bad", "named"),
    [
        ({"lines": "{"}, "lines.json is not valid UTF-8 JSON"),
        ({"script": None}, "script.md is missing"),
        ({"script": "  \n"}, "script.md is blank"),
        ({"section": None}, "bible-section.md is missing"),
        ({"section": " \n"}, "bible-section.md is blank"),
        ({"section": "A fox.\n  ## Established in episode 2"}, "bible-section.md has"),
    ],
)
def test_a_bad_file_uses_a_round_without_the_director(
    factory: Factory, fake: Fake, bad: dict[str, Any], named: str
) -> None:
    fake.set(written(**bad), written(), reviewed())
    factory.approve_vision()
    stop_before(factory, "voice")

    factory.run()

    assert named in writers(fake)[1]["stdin"]
    assert len(writers(fake)) == 2
    assert fake.runs().index(directors(fake)[0]) == 2


# Questions to the owner


@pytest.mark.parametrize(
    "rounds",
    [
        [written(), reviewed("revise", "again")] * 3,
        [
            written(lines="{"),
            written(),
            reviewed("revise", "again"),
            written(section="# A heading"),
        ],
    ],
    ids=["director", "director and checks"],
)
def test_three_rejected_rounds_ask_once(
    factory: Factory, fake: Fake, rounds: list[dict[str, Any]]
) -> None:
    fake.set(*rounds)
    original = original_bible(factory)

    factory.run()
    factory.run()

    assert "not approved in 3 rounds" in only_reason(factory)
    assert len(writers(fake)) == 3
    assert len(fake.runs()) == len(rounds)
    assert bible(factory) == original


def test_a_doubt_asks_at_once_with_the_reasons(factory: Factory, fake: Fake) -> None:
    fake.set(written(), reviewed("doubt", "the ending may frighten"))
    original = original_bible(factory)

    factory.run()

    assert "the ending may frighten" in only_reason(factory)
    assert len(writers(fake)) == 1
    assert bible(factory) == original


@pytest.mark.parametrize(
    "review",
    [reviewed("revise", "again"), reviewed("doubt", "unsure")],
    ids=["rounds used up", "doubt"],
)
def test_the_owners_approval_adds_the_section_once(
    factory: Factory, fake: Fake, review: dict[str, Any]
) -> None:
    rounds = [written(), review] * (3 if "revise" in review["stdout"] else 1)
    fake.set(*rounds)
    original = original_bible(factory)
    factory.run()
    factory.answer()
    stop_before(factory, "judge_take")

    factory.run()

    assert bible(factory) == original + "\n" + block(1)


def test_the_owners_rejection_adds_nothing(factory: Factory, fake: Fake) -> None:
    fake.set(written(), reviewed("doubt", "unsure"))
    original = original_bible(factory)
    factory.run()
    factory.answer("reject")

    factory.run()

    assert bible(factory) == original


# The tasks


@pytest.mark.parametrize("folders", ["missing", "empty"])
def test_the_tasks_name_what_the_roles_need(
    factory: Factory, fake: Fake, folders: str
) -> None:
    paths = paths_of(factory)
    if folders == "empty":
        paths.playbook.mkdir(parents=True)
        paths.lessons.mkdir(parents=True)
    fake.set(written(), reviewed())
    factory.approve_vision()
    stop_before(factory, "voice")

    factory.run()

    design = factory.data_dir / "designs" / "v6" / "DESIGN.md"
    references = (
        paths.vision,
        paths.bible,
        design,
        paths.policy,
        paths.playbook,
        paths.lessons,
    )
    files = (paths.script, paths.lines, paths.bible_section)
    (writer,), (director,) = writers(fake), directors(fake)
    for path in (*references, *files):
        assert str(path) in writer["stdin"]
        assert str(path) in director["stdin"]
    assert f"Credit limit of one voice take: {LIMIT} " in writer["stdin"]
    assert Path(writer["cwd"]) == paths.episode


def test_the_tasks_carry_the_feedback_of_the_round(
    factory: Factory, fake: Fake
) -> None:
    fake.set(written(), reviewed("revise", "make it shorter"), written(), reviewed())
    factory.approve_vision()
    stop_before(factory, "voice")

    factory.run()

    assert "make it shorter" not in writers(fake)[0]["stdin"]
    assert "make it shorter" in writers(fake)[1]["stdin"]
    assert "make it shorter" in directors(fake)[1]["stdin"]


# Failures that are not rounds


def test_a_missing_policy_starts_no_agent(factory: Factory, fake: Fake) -> None:
    factory.approve_vision()
    paths = paths_of(factory)
    paths.policy.unlink()

    factory.run()

    assert "policy/content.md is missing" in only_reason(factory)
    assert fake.runs() == []
    brief = EpisodeBrief(paths, Design(factory.data_dir / "designs/v6", ()), "")
    with pytest.raises(StepFailed, match="policy/content.md is missing"):
        factory.roles.review_script(brief)
    assert fake.runs() == []


@pytest.mark.parametrize(
    ("broken", "reason"),
    [("ledger", "usage.jsonl: line 1"), ("setting", "SettingsError")],
)
def test_a_price_that_cannot_be_had_is_a_failure_not_a_round(
    factory: Factory,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
    broken: str,
    reason: str,
) -> None:
    fake.set(written(), reviewed())
    factory.approve_vision()
    if broken == "ledger":
        ledger = factory.data_dir / "voice" / "usage.jsonl"
        ledger.parent.mkdir()
        ledger.write_text("not a ledger\n", encoding="utf-8")
    else:
        monkeypatch.delenv("ELEVENLABS_API_KEY")

    factory.run()

    assert only_reason(factory).startswith("The step failed: ")
    assert reason in only_reason(factory)
    assert (len(writers(fake)), len(directors(fake))) == (1, 0)


@pytest.mark.parametrize("decision", ["revise", "doubt"])
def test_an_answer_against_the_script_needs_a_reason(
    factory: Factory, fake: Fake, decision: str
) -> None:
    fake.set(reviewed(decision, "  "))
    paths = paths_of(factory)
    paths.episode.mkdir(parents=True)
    brief = EpisodeBrief(paths, Design(factory.data_dir / "designs/v6", ()), "")

    with pytest.raises(InvalidAgentResult, match="not why"):
        factory.roles.review_script(brief)


@pytest.mark.parametrize(
    ("broken", "named"),
    [("bible.md", "bible.md is missing"), ("section", "bible-section.md has")],
)
def test_an_unusable_bible_or_section_fails_the_voice_step(
    factory: Factory, fake: Fake, broken: str, named: str
) -> None:
    fake.set(written(), reviewed("doubt", "unsure"))
    factory.approve_vision()
    factory.run()
    paths = paths_of(factory)
    if broken == "bible.md":
        paths.bible.unlink()
    else:
        paths.bible_section.write_text("# A heading", encoding="utf-8")
    before = paths.bible.read_bytes() if paths.bible.exists() else None
    factory.answer()

    factory.run()

    assert named in only_reason(factory)
    assert factory.world.count("voice") == 0
    assert factory.world.purchases.read() == []
    assert (paths.bible.read_bytes() if paths.bible.exists() else None) == before


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (b"# Bible", b"# Bible\n\n"),
        (b"# Bible\n", b"# Bible\n\n"),
        (b"# Bible\n\n", b"# Bible\n\n"),
        (b"\xef\xbb\xbf# Bible\r\n\r\n", b"\xef\xbb\xbf# Bible\r\n\r\n"),
    ],
)
def test_the_section_follows_one_blank_line(
    tmp_path: Path, before: bytes, after: bytes
) -> None:
    paths = EpisodePaths(tmp_path, "fox", "ep-02")
    paths.episode.mkdir(parents=True)
    paths.bible.write_bytes(before)
    paths.bible_section.write_bytes(b"A fox.\n")

    Bibles(tmp_path).add_episode(paths, 2)

    assert paths.bible.read_bytes() == after + block(2, "A fox.").encode()
