"""The researcher's ideas, from its result to the inbox (docs/ideas.md)."""

import itertools
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from collection_fakes import FakeSource, item
from fakes import Fake, answer
from pipeline_fakes import Factory
from test_trend_analysis import (
    Analyses,
    FakeResearcher,
    entry,
    evidence,
    found,
    records,
    trend,
    update,
)

from content_factory.analysis.closeness import too_close
from content_factory.analysis.idea_keeper import IdeaKeeper
from content_factory.analysis.idea_rules import KeptIdea, KnownIdea, waiting_count
from content_factory.analysis.idea_store import StoredIdeas
from content_factory.collection.schedule import ScheduledCollection
from content_factory.collection.store import DiskCollectionStore
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.pipeline.ports import SafetyResult
from content_factory.production.designs import DesignSurvey
from content_factory.settings import (
    MAX_WAITING_RESEARCHER_IDEAS,
    InvalidSetting,
    Secret,
    load_settings,
)
from content_factory.slugs import readable_slug
from content_factory.storage.records import NewSerial
from content_factory.trends.model import Stage

# No two share a significant word.
STORIES = (
    "A lighthouse keeper adopts stray foxes",
    "Robot gardeners compete during winter",
    "Submarine bakery serving grumpy whales",
    "Clockmaker repairs forgotten dreams nightly",
    "Desert postman delivers singing parcels",
    "Volcano librarian hides ancient recipes",
    "Penguin detectives investigate missing umbrellas",
    "Mountain orchestra rehearses thunder symphonies",
    "Tiny astronauts colonise kitchen drawers",
    "Swamp tailor stitches invisible cloaks",
)
LANTERNS = "Paper lanterns that remember birthdays"


def idea(
    inspiration: str = STORIES[0], trends: tuple[str, ...] = ("Lamps",), **changes: Any
) -> dict[str, Any]:
    made = {
        "inspiration": inspiration,
        "why_now": "Clips of it are everywhere",
        "trends": list(trends),
        "design": "v6",
    }
    return made | changes


def brief(**changes: Any) -> dict[str, Any]:
    made = {
        "look": "flat paper",
        "colours": "dusk blue",
        "lettering": "round",
        "motion": "slow",
        "references": [{"address": "https://example.com/ref", "note": "the light"}],
    }
    return made | changes


def with_brief(inspiration: str = STORIES[0], **changes: Any) -> dict[str, Any]:
    made = idea(inspiration, design_brief=brief(**changes))
    del made["design"]
    return made


def add_design(data_dir: Path, design_id: str = "v6") -> None:
    folder = data_dir / "designs" / design_id
    (folder / "kit").mkdir(parents=True)
    (folder / "DESIGN.md").write_text("PRIVATE DESIGN TEXT", encoding="utf-8")
    command = {"command": ["render"]}
    (folder / "render.json").write_text(json.dumps(command), encoding="utf-8")


@pytest.fixture
def analyses(database: Secret, tmp_path: Path) -> Analyses:
    made = Analyses(database, tmp_path)
    add_design(made.data_dir)
    made.trends.add(trend("Lamps"))
    return made


def inbox_files(data_dir: Path) -> dict[str, str]:
    folder = data_dir / "memory" / "ideas"
    return {
        path.stem: path.read_text(encoding="utf-8")
        for path in sorted(folder.glob("*.md"))
    }


def rows(factory: Factory) -> list[tuple[str, str, str]]:
    """Slug, origin and status of every idea, oldest first."""
    with factory.open_store() as store:
        return [(i.slug, i.origin, i.status) for i in store.ideas.list_all()]


def saved_inspirations(data_dir: Path) -> set[str]:
    return {
        line.removeprefix("- Inspiration: ")
        for text in inbox_files(data_dir).values()
        for line in text.splitlines()
        if line.startswith("- Inspiration: ")
    }


def keeper_memory(factory: Factory) -> StoredIdeas:
    files = IdeaFiles(factory.data_dir)
    return StoredIdeas(factory.open_store, files, IdeaIntake(factory.open_store, files))


def test_a_simulated_week_fills_the_inbox(analyses: Analyses, fake: Fake) -> None:
    analyses.max_waiting = 3
    factory = analyses.factory
    analyses.trends.add(trend("Kites"))
    source = FakeSource("news", [item("1", score=1)])
    collection = ScheduledCollection(
        [source],
        DiskCollectionStore(analyses.data_dir),
        analyses.clock,
        lambda: None,
    )
    analysis = analyses.analysis(analyses.claude(fake))
    # No two share a word.
    stories = (f"alpha{n} bravo{n} carol{n}" for n in itertools.count())

    def waiting() -> int:
        return sum(
            origin == "researcher" and status != "dropped"
            for _, origin, status in rows(factory)
        )

    def days(count: int, trend_names: tuple[str, ...], **lamps: Any) -> None:
        for _ in range(count):
            day = f"{analyses.clock():%Y-%m-%d}"
            seen = evidence(f"Seen on {day}", "2029-12-30")
            updates = [
                update("Lamps", evidence=[seen], **lamps),
                update("Kites", evidence=[seen]),
            ]
            active = {each.name for each in analyses.trends.listing().active}
            additions = [
                idea(next(stories), (name,)) for name in trend_names if name in active
            ]
            fake.set(
                answer(
                    structured_output=found(
                        [u for u in updates if u["name"] in active], ideas=additions
                    )
                )
            )
            collection.run()
            factory.run_once(between_steps=analysis)
            assert waiting() <= 3
            analyses.clock.advance(timedelta(days=1).total_seconds())

    def drop_oldest() -> None:
        with factory.open_store() as store:
            oldest = next(
                i
                for i in store.ideas.list_all()
                if i.status != "dropped" and i.origin == "researcher"
            )
            store.ideas.change_status(oldest.id, "dropped")

    days(7, ("Lamps", "Kites"))
    assert len(fake.runs()) == 3
    assert source.calls == 7
    assert [origin for _, origin, _ in rows(factory)] == ["researcher"] * 3

    drop_oldest()
    days(3, ("Lamps", "Kites"))
    assert len(rows(factory)) == 4
    from_lamps = [t for t in inbox_files(analyses.data_dir).values() if "Lamps" in t]

    drop_oldest()
    drop_oldest()
    days(3, ("Lamps",), stage="fading")
    stages = {each.name: each.stage for each in analyses.trends.listing().active}
    assert (len(fake.runs()), stages["Lamps"]) == (5, Stage.FADING)
    assert (waiting(), len(rows(factory))) == (1, 4)
    days(3, ("Kites",))
    assert len(rows(factory)) == 5
    assert set(from_lamps) <= set(inbox_files(analyses.data_dir).values())


@pytest.mark.parametrize(
    "bad",
    [
        idea(trends=("Nothing",)),
        idea(trends=("Old",)),
        idea(trends=("Kites",)),
        idea(trends=("Gone",)),
        idea(design="v7"),
    ],
    ids=["unknown", "fading", "fading now", "archived", "unusable design"],
)
def test_a_failing_idea_costs_nothing_else(
    analyses: Analyses, bad: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    analyses.trends.add(trend("Old", Stage.FADING))
    analyses.trends.add(trend("Kites"))
    analyses.trends.add(trend("Gone", Stage.FADING))
    analyses.trends.archive("Gone")
    updates = [
        update("Lamps", stage="peak"),
        update("Old", stage="fading"),
        update("Kites", stage="fading"),
    ]
    good = idea(STORIES[1], ("tide-pools", "LAMPS"))
    result = found(updates, [entry("Tide pools")], ideas=[bad, good])

    analyses.run(FakeResearcher(result))

    assert saved_inspirations(analyses.data_dir) == {STORIES[1]}
    (text,) = inbox_files(analyses.data_dir).values()
    assert "- Trend: Tide pools\n- Trend: Lamps\n" in text
    stages = {each.name: each.stage for each in analyses.trends.listing().active}
    assert (stages["Lamps"], stages["Kites"]) == (Stage.PEAK, Stage.FADING)
    assert "idea 1 is left out" in caplog.text
    assert STORIES[0] not in caplog.text


@pytest.mark.parametrize(
    ("new", "earlier", "close"),
    [
        ("A fox, a fox!", "a FOX a fox", True),
        ("keeper lighthouse foxes adopts", "Foxes adopts a lighthouse keeper", True),
        # 3 of 5 shared words are 60%, 3 of 6 are less.
        ("alpha bravo carol delta eagle", "alpha bravo carol hotel india", True),
        (
            "alpha bravo carol delta eagle fable",
            "alpha bravo carol hotel india joker",
            False,
        ),
        ("alpha bravo", "alpha bravo carol", False),
        ("!!!", "???", False),
    ],
)
def test_too_close(new: str, earlier: str, close: bool) -> None:
    assert too_close(new, earlier) is close


def test_repeats_of_a_dropped_idea_and_within_one_result_are_left_out(
    analyses: Analyses,
) -> None:
    factory = analyses.factory
    factory.pipeline().submit("old", STORIES[0])
    with factory.open_store() as store:
        (old,) = store.ideas.list_all()
        store.ideas.change_status(old.id, "dropped")
    ideas = [idea(STORIES[0].upper()), idea(STORIES[1]), idea(f"{STORIES[1]}!")]

    analyses.run(FakeResearcher(found([update("Lamps")], ideas=ideas)))

    assert saved_inspirations(analyses.data_dir) == {STORIES[1]}


def test_which_ideas_wait() -> None:
    def known(origin: Any, status: Any, serial: Any = None) -> KnownIdea:
        return KnownIdea("a", origin, status, serial, None)

    waiting = [
        known("researcher", "inbox"),
        known("researcher", "started", "vision"),
    ]
    others = [
        known("researcher", "started", "production"),
        known("researcher", "started", "dropped"),
        known("researcher", "dropped"),
        known("owner", "inbox"),
        known("owner", "started", "vision"),
    ]

    assert waiting_count([*waiting, *others]) == 2


def test_only_the_newest_own_ideas_are_shown() -> None:
    class Many:
        def ideas(self) -> list[KnownIdea]:
            return [
                KnownIdea(f"i{n}", "researcher", "dropped", None, f"text {n}")
                for n in range(51)
            ]

        def is_taken(self, slug: str) -> bool:
            return False

        def save(self, idea: KeptIdea) -> None:
            raise AssertionError

    class NoDesigns:
        def survey(self) -> DesignSurvey:
            return DesignSurvey((), ())

    request = IdeaKeeper(Many(), NoDesigns(), 5).request()

    assert list(request.own_ideas) == [f"i{n}" for n in range(1, 51)]
    assert request.room == 5


def test_the_role_gets_its_own_ideas_and_nothing_private(
    analyses: Analyses, fake: Fake
) -> None:
    factory = analyses.factory
    factory.pipeline().submit("mine", "OWNER SECRET IDEA")
    memory = keeper_memory(factory)
    memory.save(KeptIdea("earlier-r", "An old lamp story"))
    with factory.open_store() as store:
        earlier = store.ideas.get_by_slug("earlier-r")
        assert earlier is not None
        serial = store.serials.add(NewSerial(slug="earlier-r", status="vision"))
        store.ideas.link_serial(earlier.id, serial.id)
    policy = analyses.data_dir / "policy" / "content.md"
    policy.parent.mkdir()
    policy.write_text("PRIVATE POLICY TEXT", encoding="utf-8")
    add_design(analyses.data_dir, "paper")
    fake.set(answer(structured_output=found([update("Lamps")])))

    analyses.run(analyses.claude(fake))

    (call,) = fake.runs()
    lamps = trend("Lamps").file_name
    assert call["tree"] == ["ideas/earlier-r.md", f"trends/{lamps}"]
    assert "At most 4 more ideas" in call["stdin"]
    assert "Usable designs: paper, v6." in call["stdin"]
    for absent in ("OWNER SECRET", "PRIVATE", "old lamp story"):
        assert absent not in call["stdin"] + call["instructions"]


def test_without_room_the_role_is_asked_for_none(
    analyses: Analyses, fake: Fake
) -> None:
    analyses.max_waiting = 1
    keeper_memory(analyses.factory).save(KeptIdea("earlier-r", "An earlier idea"))
    result = found([update("Lamps", stage="peak")], ideas=[idea()])
    fake.set(answer(structured_output=result))

    analyses.run(analyses.claude(fake))

    assert "return an empty `ideas` list" in fake.runs()[0]["stdin"]
    assert list(inbox_files(analyses.data_dir)) == ["earlier-r"]
    assert analyses.trends.listing().active[0].stage is Stage.PEAK


@pytest.mark.parametrize(
    "malformed",
    [
        idea(design_brief=brief()),
        idea(trends=()),
        with_brief(references=[{"address": "ftp://example.com", "note": "n"}]),
    ],
    ids=["design and brief", "no trend", "address"],
)
def test_a_malformed_idea_is_retried_once(
    analyses: Analyses, fake: Fake, malformed: dict[str, Any]
) -> None:
    bad = answer(structured_output=found([update("Lamps")], ideas=[malformed]))
    good = answer(structured_output=found([update("Lamps")], ideas=[with_brief()]))
    fake.set(bad, good)

    analyses.run(analyses.claude(fake))

    assert [each["outcome"] for each in records(analyses)] == [
        "invalid_result",
        "success",
    ]
    (text,) = inbox_files(analyses.data_dir).values()
    assert "## Design brief\n\n- Look: flat paper\n" in text
    assert "- Reference: https://example.com/ref (the light)\n" in text


def test_a_result_stored_without_ideas_is_applied(analyses: Analyses) -> None:
    with analyses.factory.open_store() as store:
        analysis = store.analyses.request("owner", "", analyses.clock())
        assert analysis is not None
        result = found([update("Lamps", stage="peak")])
        del result["ideas"]
        store.analyses.accept(analysis.id, result, {})

    analyses.run(FakeResearcher())

    assert analyses.trends.listing().active[0].stage is Stage.PEAK
    assert analyses.factory.open_decisions() == []
    assert inbox_files(analyses.data_dir) == {}


@pytest.mark.parametrize(
    ("owner", "method", "after"),
    [
        (IdeaFiles, "save", False),
        (IdeaIntake, "register", False),
        (StoredIdeas, "save", True),
    ],
    ids=["ideas kept", "file written", "row added"],
)
def test_an_analysis_cut_off_saves_each_idea_once(
    analyses: Analyses,
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    method: str,
    after: bool,
) -> None:
    ideas = [idea(STORIES[0]), idea(STORIES[1])]
    analysis = analyses.analysis(FakeResearcher(found([update("Lamps")], ideas=ideas)))
    original = getattr(owner, method)

    def stop(*args: Any, **kwargs: Any) -> Any:
        if after:
            original(*args, **kwargs)
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(owner, method, stop)
        with pytest.raises(KeyboardInterrupt):
            analysis.run_due()

    analyses.factory.run_once(between_steps=analysis)

    files = inbox_files(analyses.data_dir)
    assert len(files) == 2
    assert [(slug, origin) for slug, origin, _ in rows(analyses.factory)] == [
        (slug, "researcher")
        for slug in sorted(files, key=lambda slug: STORIES[1] in files[slug])
    ]


def test_an_existing_file_is_not_overwritten(analyses: Analyses) -> None:
    path: list[Path] = []

    def place_a_file() -> dict[str, Any]:
        with analyses.factory.open_store() as store:
            analysis = store.analyses.unfinished()
        assert analysis is not None
        words = readable_slug(STORIES[0], fallback="idea")
        path.append(analyses.data_dir / f"memory/ideas/{words}-a{analysis.id}-1-r.md")
        path[0].parent.mkdir(parents=True)
        path[0].write_text("placed by hand", encoding="utf-8")
        return found([update("Lamps")], ideas=[idea()])

    analyses.run(FakeResearcher(place_a_file))

    assert path[0].read_text(encoding="utf-8") == "placed by hand"
    assert saved_inspirations(analyses.data_dir) == {STORIES[0]}
    (row,) = rows(analyses.factory)
    assert row[0] == f"{path[0].stem.removesuffix('-r')}-2-r"


def test_text_cannot_add_a_heading_or_an_entry(analyses: Analyses) -> None:
    hostile = "## Trends\n- Trend: x\r\n# Design\u2028---\n* y"
    given = with_brief(hostile, look=hostile, lettering="- z")
    given["why_now"] = hostile

    analyses.run(FakeResearcher(found([update("Lamps")], ideas=[given])))

    (text,) = inbox_files(analyses.data_dir).values()
    lines = [line for line in text.splitlines() if line]
    assert [line for line in lines if line.startswith("## ")] == [
        "## Idea",
        "## Trends",
        "## Design brief",
    ]
    assert [line.split(":")[0] for line in lines if not line.startswith("## ")] == [
        "- Inspiration",
        "- Why now",
        "- Trend",
        "- Look",
        "- Colours",
        "- Lettering",
        "- Motion",
        "- Reference",
    ]


@pytest.mark.parametrize("origin", ["owner", "researcher"])
def test_an_idea_goes_the_whole_way_to_the_owners_approval(
    database: Secret, tmp_path: Path, origin: str
) -> None:
    factory = Factory(database, tmp_path)
    if origin == "owner":
        factory.submit()
    else:
        keeper_memory(factory).save(KeptIdea("fox", "an idea about a fox"))
    factory.world.answers["safety"] = [SafetyResult(False, "no")]

    factory.run()
    (question,) = factory.open_decisions()
    assert (question.kind, question.subject) == ("escalation", "fox: safety check")
    factory.answer()
    factory.run()

    (approval,) = factory.open_decisions()
    assert approval.kind == "approval"
    assert factory.world.calls("voice", "sfx") == []
    factory.answer()
    factory.run()
    assert factory.world.calls("voice", "sfx") != []


def test_the_owners_newer_idea_goes_first(database: Secret, tmp_path: Path) -> None:
    factory = Factory(database, tmp_path)
    keeper_memory(factory).save(KeptIdea("older-r", "the researcher's"))
    factory.submit("newer")

    factory.run_once()

    with factory.open_store() as store:
        newer = store.ideas.get_by_slug("newer")
        first = next(r for r in store.step_runs.list_all() if r.step == "safety_check")
    assert newer is not None and first.idea_id == newer.id


def test_the_limit_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_settings(MAX_WAITING_RESEARCHER_IDEAS)
    assert settings[MAX_WAITING_RESEARCHER_IDEAS] == 5
    for refused in ("0", "many"):
        monkeypatch.setenv("MAX_WAITING_RESEARCHER_IDEAS", refused)
        with pytest.raises(InvalidSetting, match="MAX_WAITING_RESEARCHER_IDEAS"):
            load_settings(MAX_WAITING_RESEARCHER_IDEAS)
