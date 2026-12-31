"""The reads of the Memory page: trends, the ideas made from them and the state of
collection and analysis.
"""

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest
from collection_fakes import FakeSource, item
from pipeline_fakes import Factory
from test_api_app import web
from test_api_reads_and_writes import Api
from test_trend_analysis import Analyses, FakeResearcher, trend

from content_factory.analysis.idea_document import idea_document, read_trends
from content_factory.analysis.idea_rules import KeptIdea
from content_factory.analysis.idea_store import StoredIdeas
from content_factory.analysis.proposals import IdeaProposal
from content_factory.collection.schedule import ScheduledCollection
from content_factory.collection.status import CollectionStatus
from content_factory.collection.store import DiskCollectionStore
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.production.ports import StepFailed
from content_factory.settings import Secret
from content_factory.storage.records import DesignStatus, NewDesignJob, NewSerial
from content_factory.trends.model import Stage
from content_factory.trends.store import TrendStore


def document(*trends: str) -> str:
    proposal = IdeaProposal(
        inspiration="A lamp", why_now="It is dark", trends=trends, design="v6"
    )
    return idea_document(proposal, trends, "v6")


@pytest.fixture
def api(database: Secret, tmp_path: Path) -> Api:
    return Api(database, tmp_path)


def keep(factory: Factory, slug: str, text: str) -> None:
    files = IdeaFiles(factory.data_dir)
    intake = IdeaIntake(factory.open_store, files)
    StoredIdeas(factory.open_store, files, intake).save(KeptIdea(slug, text))


def trends_and_ideas(api: Api) -> None:
    store = TrendStore(api.factory.data_dir)
    store.add(trend("Lamps"))
    store.add(trend("Old maps", Stage.FADING))
    store.archive("Old maps")
    damaged = api.factory.data_dir / "memory" / "trends" / "broken.md"
    damaged.write_text("secret words", encoding="utf-8")


def test_the_idea_file_names_its_trends_again() -> None:
    assert read_trends(document("Lamps", "Old maps")) == ["Lamps", "Old maps"]
    assert read_trends("## Idea\n\n- Trend: Lamps\n") == []


def test_trends_with_their_ideas(api: Api) -> None:
    trends_and_ideas(api)
    keep(api.factory, "waits-r", document("LAMPS!"))
    keep(api.factory, "begun-r", document("Lamps", "Old maps"))
    keep(api.factory, "gone-r", document("Lamps"))
    api.factory.submit("mine")
    mine = api.factory.data_dir / "memory" / "ideas" / "mine.md"
    mine.write_text(document("Lamps"), encoding="utf-8")
    with api.factory.open_store() as store:
        begun = store.ideas.get_by_slug("begun-r")
        gone = store.ideas.get_by_slug("gone-r")
        assert begun is not None and gone is not None
        serial = store.serials.add(NewSerial(slug="begun", status="vision"))
        store.ideas.link_serial(begun.id, serial.id)
        store.ideas.change_status(begun.id, "started")
        store.ideas.change_status(gone.id, "dropped")

    with web(api) as client:
        answered = client.get("/api/trends")

    assert answered.status_code == 200
    found = answered.json()
    (active,) = found["active"]
    (archived,) = found["archived"]
    assert (active["name"], active["stage"]) == ("Lamps", "rising")
    assert active["evidence"][0]["address"].startswith("https://")
    assert [tuple(each.values()) for each in active["ideas"]] == [
        ("waits-r", "inbox", None),
        ("begun-r", "started", "begun"),
        ("gone-r", "dropped", None),
    ]
    assert archived["name"] == "Old maps"
    assert [each["slug"] for each in archived["ideas"]] == ["begun-r"]
    (unreadable,) = found["unreadable"]
    assert unreadable["name"] == "broken.md" and unreadable["reason"]
    assert "secret words" not in answered.text


def test_the_inbox_says_where_each_trend_is(api: Api) -> None:
    trends_and_ideas(api)
    keep(api.factory, "waits-r", document("lamps", "Old maps", "Kites"))
    api.factory.submit("mine")

    with web(api) as client:
        inbox = {each["slug"]: each for each in client.get("/api/inbox").json()}
        listed = client.get("/api/trends").json()

    linked = inbox["waits-r"]["trends"]
    assert [(each["name"], each["state"]) for each in linked] == [
        ("Lamps", "active"),
        ("Old maps", "archived"),
        ("Kites", "not_found"),
    ]
    assert linked[0]["id"] == listed["active"][0]["id"]
    assert inbox["mine"]["trends"] == []


def test_the_status_of_research(database: Secret, tmp_path: Path) -> None:
    api = Api(database, tmp_path)
    analyses = Analyses(database, tmp_path)
    analyses.factory = api.factory
    source = FakeSource("news", [item("1")])
    store = DiskCollectionStore(api.factory.data_dir)
    collection = ScheduledCollection([source], store, api.factory.clock, lambda: None)
    status = CollectionStatus([source], store, api.factory.clock, collection)
    collection.run()
    failing = FakeResearcher(StepFailed("text from the web"))
    analyses.run(failing)
    api.factory.clock.advance(60)
    analyses.request()
    analyses.run(FakeResearcher(RuntimeError("a secret in the message")))

    with web(api, collection=status) as client:
        answered = client.get("/api/research")

    found = answered.json()
    last = found["analysis"]["last"]
    # The first failure's question is open, so the second asked none.
    assert (last["status"], last["decision_id"]) == ("failed", None)
    assert last["failure_reason"] == "an unexpected error (RuntimeError)"
    assert "secret" not in answered.text
    assert found["analysis"]["unfinished"] is None
    assert found["analysis"]["worker"] == "running"
    (news,) = found["sources"]
    assert (news["name"], news["state"]) == ("news", "ok")


def test_a_request_held_by_a_plan_wait(database: Secret, tmp_path: Path) -> None:
    api = Api(database, tmp_path)
    analyses = Analyses(database, tmp_path)
    analyses.factory = api.factory
    analyses.request()
    until = api.factory.clock() + timedelta(hours=1)
    with api.factory.open_store() as store:
        analysis = store.analyses.unfinished()
        assert analysis is not None
        store.analyses.wait(analysis.id, until)

    with web(api) as client:
        found = client.get("/api/research").json()["analysis"]

    assert found["unfinished"]["status"] == "waiting"
    assert found["unfinished"]["waits_until"] == found["next_due"]
    assert date.fromisoformat(found["next_due"][:10]) == until.date()


def test_with_the_schedule_off_nothing_is_due(api: Api) -> None:
    with web(api, scheduled_analysis=False) as client:
        found = client.get("/api/research").json()["analysis"]

    assert (found["scheduled"], found["next_due"]) == (False, None)


def test_every_design_job_is_listed(api: Api) -> None:
    now = api.factory.clock()
    with api.factory.open_store() as store:
        statuses: list[tuple[str, DesignStatus]] = [
            ("rejected-first", "rejected"),
            ("open-old", "ready"),
            ("approved-later", "approved"),
            ("open-new", "waiting"),
        ]
        for hours, (name, status) in enumerate(statuses):
            job = store.design_jobs.request(
                NewDesignJob(idea_slug=name, name=name, brief={}, requested_at=now)
            )
            assert job is not None
            ended = now + timedelta(hours=hours)
            if status in ("approved", "rejected"):
                store.design_jobs.save(replace(job, status=status, ended_at=ended))
            else:
                store.design_jobs.save(replace(job, status=status))

    with web(api) as client:
        listed = client.get("/api/design-jobs").json()

    assert [each["name"] for each in listed] == [
        "open-old",
        "open-new",
        "approved-later",
        "rejected-first",
    ]
