"""The design library (docs/design-library.md), with made-up designs and media."""

import io
import shutil
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from PIL import Image
from pipeline_fakes import Factory
from shared_media import SharedMedia
from starlette.testclient import TestClient
from test_api_app import OWNER, web
from test_api_media import link_folder, put
from test_api_reads_and_writes import Api
from test_design_job import (
    BRIEF,
    NAME,
    CopyRenderer,
    Designs,
    demo_video,
    designs,
    files,
)

from content_factory.cli import main
from content_factory.design_jobs.asking import LibraryBuilds
from content_factory.design_library.editor import LibraryEditor
from content_factory.design_library.library import DesignLibrary, OfferedDesigns
from content_factory.design_library.picture_folder import DiskPictureFiles
from content_factory.design_library.sources import DemoStills, EpisodeStills
from content_factory.design_library.stills_maker import StillsMaker
from content_factory.errors import StorageError
from content_factory.locking import file_lock
from content_factory.production.designs import DesignFolders
from content_factory.production.episode import EpisodePaths
from content_factory.production.exclusive import RENDER_LOCK, ExclusiveRenderer
from content_factory.production.ports import RenderResult
from content_factory.settings import Secret
from content_factory.storage.records import (
    DesignEntry,
    DesignEntryStatus,
    DesignPicture,
    EpisodeStatus,
    NewDesignEntry,
    NewDesignPicture,
    NewEpisode,
    NewSerial,
    PictureKind,
)

__all__ = ["demo_video", "designs"]  # fixtures of the design job's tests

STILLS = [b"still %d" % number for number in range(1, 7)]


class Shelf:
    """A data folder and a database with the library on them."""

    def __init__(self, database: Secret, folder: Path) -> None:
        self.api = Api(database, folder)
        self.factory: Factory = self.api.factory
        self.data_dir = self.factory.data_dir
        self.lines: list[str] = []
        self.renderer: Any = None
        self.library = DesignLibrary(
            self.factory.open_store,
            DesignFolders(self.data_dir),
            DiskPictureFiles(self.data_dir),
        )

    def folder(self, design_id: str, *, demo: bool = False) -> Path:
        folder = self.data_dir / "designs" / design_id
        put(folder / "DESIGN.md")
        put(folder / "kit" / "tool.js")
        (folder / "render.json").write_text('{"command": ["render"]}', "utf-8")
        if demo:
            put(folder / "kit" / "demo" / "scene.json")
        return folder

    def stored(
        self, design_id: str, status: DesignEntryStatus, **changes: Any
    ) -> DesignEntry:
        if status == "proposed":
            changes.setdefault("brief", {"look": "made up"})
        entry = NewDesignEntry(design_id=design_id, status=status, **changes)
        with self.factory.open_store() as store:
            return store.design_library.add(entry)

    def picture(
        self, entry: DesignEntry, file_name: str, source: str | None = None
    ) -> DesignPicture:
        kind: PictureKind = "still" if source is None else "reference"
        put(DiskPictureFiles(self.data_dir).path(entry.design_id, kind, file_name))
        new = NewDesignPicture(
            entry_id=entry.id,
            kind=kind,
            file_name=file_name,
            position=1,
            source=source,
        )
        with self.factory.open_store() as store:
            return store.design_library.add_picture(new)

    def episode(
        self,
        design_id: str,
        status: EpisodeStatus,
        number: int,
        video: Path | None,
        slug: str = "fox",
    ) -> Path:
        with self.factory.open_store() as store:
            serial = store.serials.get_by_slug(slug) or store.serials.add(
                NewSerial(slug=slug, status="production", design_id=design_id)
            )
            store.episodes.add(
                NewEpisode(serial_id=serial.id, number=number, status=status)
            )
        paths = EpisodePaths(self.data_dir, slug, f"ep-{number:02d}")
        paths.episode.mkdir(parents=True, exist_ok=True)
        if video is not None:
            paths.video.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(video, paths.video)
        return paths.episode

    def make_stills(self) -> bool:
        renderer = ExclusiveRenderer(self.renderer)
        return StillsMaker(
            self.library,
            DesignFolders(self.data_dir),
            (
                DemoStills(self.data_dir, renderer),
                EpisodeStills(self.data_dir, self.factory.open_store),
            ),
            self.lines.append,
        ).run()

    def stills(self, design_id: str) -> list[bytes]:
        return [
            picture.path.read_bytes()
            for design in self.library.designs()
            if design.design_id == design_id
            for picture in design.pictures
            if picture.kind == "still"
        ]


@pytest.fixture
def shelf(database: Secret, tmp_path: Path) -> Shelf:
    return Shelf(database, tmp_path)


@pytest.fixture
def client(shelf: Shelf) -> Iterator[TestClient]:
    with web(shelf.api) as client:
        yield client


@pytest.fixture(scope="session")
def short_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    media = SharedMedia(tmp_path_factory.getbasetemp().parent / "library-media")

    def render(path: Path) -> None:
        source = "testsrc2=size=128x96:rate=10:duration=1.2"
        command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source]
        subprocess.run([*command, "-pix_fmt", "yuv420p", str(path)], check=True)

    return media.file("episode.mp4", render)


# 1: a hand-placed design


def test_a_hand_placed_design_is_listed_as_ready(
    shelf: Shelf, client: TestClient
) -> None:
    shelf.folder("paper")
    put(shelf.data_dir / "designs" / "unusable" / "DESIGN.md")

    assert client.get("/api/designs").json() == [
        {
            "id": "paper",
            "name": "paper",
            "description": None,
            "status": "ready",
            "pictures": [],
            "links": [],
            "job": None,
        }
    ]
    with shelf.factory.open_store() as store:
        assert store.design_library.list_all() == []


# 2: the status rules


@pytest.mark.parametrize(
    "stored, usable, shown",
    [
        ("archived", True, "archived"),
        ("archived", False, "archived"),
        (None, True, "ready"),
        ("proposed", True, "ready"),
        ("being_made", True, "ready"),
        ("ready", True, "ready"),
        ("proposed", False, "proposed"),
        ("being_made", False, "being_made"),
        ("ready", False, None),
    ],
)
def test_status_rules(
    shelf: Shelf, stored: DesignEntryStatus | None, usable: bool, shown: str | None
) -> None:
    if usable:
        shelf.folder("paper")
    if stored is not None:
        shelf.picture(shelf.stored("paper", stored), "still-1.jpg")

    listed = shelf.library.designs()

    assert [each.status for each in listed] == ([] if shown is None else [shown])
    with shelf.factory.open_store() as store:
        assert len(store.design_library.list_pictures()) == (stored is not None)


def test_the_order_is_by_name_ignoring_case(shelf: Shelf) -> None:
    shelf.stored("c", "proposed", name="beta")
    shelf.stored("b", "proposed", name="Alpha")
    shelf.folder("Gamma")

    assert [each.name for each in shelf.library.designs()] == ["Alpha", "beta", "Gamma"]


def test_a_picture_without_its_file_is_not_reported(shelf: Shelf) -> None:
    entry = shelf.stored("paper", "proposed")
    shelf.picture(entry, "still-1.jpg")
    DiskPictureFiles(shelf.data_dir).path("paper", "still", "still-1.jpg").unlink()

    (design,) = shelf.library.designs()

    assert design.pictures == ()


# 3: stored data


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE design_entries SET status = 'draft'",
        "UPDATE design_entries SET origin = 'stranger'",
        "UPDATE design_entries SET brief = NULL",
        "UPDATE design_pictures SET kind = 'photo'",
        "UPDATE design_pictures SET kind = 'still'",
    ],
)
def test_the_database_refuses_bad_values(
    shelf: Shelf, database: Secret, statement: str
) -> None:
    entry = shelf.stored("paper", "proposed")
    shelf.picture(entry, "a.png", "https://example.com/a")

    with (
        psycopg.connect(database.get_secret_value()) as connection,
        pytest.raises(psycopg.errors.CheckViolation),
    ):
        connection.execute(statement.encode())


def test_a_second_entry_with_the_same_id_is_refused(shelf: Shelf) -> None:
    shelf.stored("paper", "ready")

    with pytest.raises(StorageError, match="duplicate"):
        shelf.stored("paper", "archived")


def test_a_brief_reads_back_unchanged(shelf: Shelf) -> None:
    brief = {
        "look": "Paper",
        "references": [{"address": "https://example.com", "note": "light"}],
    }
    shelf.stored("paper", "proposed", brief=brief, origin="researcher")

    with shelf.factory.open_store() as store:
        (entry,) = store.design_library.list_all()

    assert (entry.brief, entry.origin) == (brief, "researcher")


def test_saved_stills_replace_the_old_and_keep_the_references(shelf: Shelf) -> None:
    entry = shelf.stored("paper", "proposed")
    shelf.picture(entry, "a.png", "https://example.com/a")
    shelf.library.save_stills("paper", STILLS)

    shelf.library.save_stills("paper", STILLS[::-1])

    (design,) = shelf.library.designs()
    assert shelf.stills("paper") == STILLS[::-1]
    assert [each.kind for each in design.pictures].count("reference") == 1
    assert design.status == "proposed"


# 4, 5 and 6: design jobs


def library_of(designs: Designs) -> DesignLibrary:
    return DesignLibrary(
        designs.factory.open_store,
        DesignFolders(designs.data_dir),
        DiskPictureFiles(designs.data_dir),
    )


def assert_published_once(designs: Designs, stills: int = 6) -> None:
    assert designs.job().status == "approved"
    assert designs.survey() == ([NAME], ())
    (design,) = library_of(designs).designs()
    assert (design.design_id, design.name) == (NAME, NAME)
    assert (design.status, design.description) == ("ready", BRIEF.look)
    assert len(design.pictures) == stills
    approved = designs.folder() / "material" / f"round-{designs.job().round}"
    for picture in design.pictures:
        assert picture.path.read_bytes() == (approved / picture.path.name).read_bytes()
    with designs.factory.open_store() as store:
        assert len(store.design_library.list_pictures()) == stills


def test_a_finished_job_passes_on_its_stills(designs: Designs) -> None:
    designs.start()
    designs.approve_text()

    designs.answer()

    assert_published_once(designs)


@pytest.mark.parametrize("broken_at", ["after the move", "while saving"])
def test_an_interrupted_publishing_is_finished_later(
    designs: Designs, monkeypatch: pytest.MonkeyPatch, broken_at: str
) -> None:
    designs.start()
    designs.approve_text()
    write = DiskPictureFiles.write
    written: list[str] = []

    def fail(self: DiskPictureFiles, *args: Any) -> None:
        if broken_at == "while saving" and len(written) < 3:
            write(self, *args)
            written.append(args[2])
            return
        raise PermissionError(13, "locked")

    monkeypatch.setattr(DiskPictureFiles, "write", fail)
    designs.answer()
    assert designs.job().status != "approved"
    assert library_of(designs).designs()[0].pictures == ()
    monkeypatch.setattr(DiskPictureFiles, "write", write)

    designs.work()

    assert_published_once(designs)


def test_a_blocked_picture_folder_delays_the_end_of_the_job(
    designs: Designs, caplog: pytest.LogCaptureFixture
) -> None:
    designs.start()
    designs.approve_text()
    blocker = designs.data_dir / "design-pictures" / NAME
    put(blocker)

    designs.answer()

    assert designs.job().status != "approved"
    assert designs.factory.open_decisions() == []
    assert "a file is where a folder must go" in caplog.text
    blocker.unlink()

    designs.work()

    assert_published_once(designs)


def test_a_job_without_its_kept_stills_still_ends(
    designs: Designs, monkeypatch: pytest.MonkeyPatch
) -> None:
    designs.start()
    designs.approve_text()
    for still in (designs.folder() / "material" / "round-1").glob("*.jpg"):
        still.unlink()

    designs.answer()

    assert_published_once(designs, stills=0)


@pytest.mark.parametrize("when", ["at the start", "before approval"])
def test_a_job_does_not_take_over_a_proposed_design(
    designs: Designs, when: str
) -> None:
    def propose() -> DesignEntry:
        with designs.factory.open_store() as store:
            return store.design_library.add(
                NewDesignEntry(design_id=NAME, status="proposed", brief={})
            )

    entry = propose() if when == "at the start" else None
    designs.start()
    designs.approve_text()
    entry = entry or propose()

    designs.answer()

    assert designs.job().name == f"{NAME}-2"
    with designs.factory.open_store() as store:
        assert entry in store.design_library.list_all()


# 7: stills from a demo


def test_stills_from_the_demo_of_the_kit(shelf: Shelf, demo_video: Path) -> None:
    folder = shelf.folder("paper", demo=True)
    before = files(folder)
    shelf.renderer = CopyRenderer(demo_video)

    assert shelf.make_stills()
    assert shelf.make_stills()

    assert len(shelf.renderer.rendered) == 1
    assert len(shelf.stills("paper")) == 6
    assert all(each.startswith(b"\xff\xd8") for each in shelf.stills("paper"))
    assert files(folder) == before
    assert shelf.lines == ["paper: stills made"]


def test_a_design_with_references_only_gets_stills(
    shelf: Shelf, demo_video: Path
) -> None:
    shelf.folder("paper", demo=True)
    shelf.picture(shelf.stored("paper", "ready"), "a.png", "https://example.com/a")
    shelf.renderer = CopyRenderer(demo_video)

    assert shelf.make_stills()

    assert len(shelf.stills("paper")) == 6


@pytest.mark.parametrize("where", ["the demo", "inside the demo"])
def test_a_demo_with_a_link_is_refused(
    shelf: Shelf, demo_video: Path, tmp_path: Path, where: str
) -> None:
    folder = shelf.folder("paper", demo=where == "inside the demo")
    put(tmp_path / "outside" / "secret.txt")
    link = folder / "kit" / "demo"
    link_folder(link if where == "the demo" else link / "away", tmp_path / "outside")
    shelf.renderer = CopyRenderer(demo_video)

    assert not shelf.make_stills()

    assert shelf.renderer.rendered == []
    assert shelf.lines[0].startswith("paper: failed: kit/demo")


# 8: stills from an episode


def test_stills_from_the_newest_finished_episode(
    shelf: Shelf, short_video: Path, demo_video: Path
) -> None:
    shelf.folder("paper")
    shelf.renderer = CopyRenderer(demo_video)
    # Older, and would not be readable.
    broken = shelf.data_dir / "broken.mp4"
    broken.write_bytes(b"not a video")
    shelf.episode("paper", "published", 1, broken)
    newest = shelf.episode("paper", "approved", 2, short_video)
    shelf.episode("paper", "draft_sent", 3, None)
    for number, status in enumerate(("pending", "production", "dropped"), start=4):
        shelf.episode("paper", status, number, broken)  # type: ignore[arg-type]
    before = files(newest)

    assert shelf.make_stills()

    assert shelf.renderer.rendered == []
    assert len(shelf.stills("paper")) == 6
    assert files(newest) == before


# 9: failures


def test_one_failure_does_not_stop_the_others(shelf: Shelf, demo_video: Path) -> None:
    shelf.folder("a-broken", demo=True)
    shelf.folder("b-bare")
    shelf.folder("c-works", demo=True)
    shelf.renderer = CopyRenderer(demo_video, RenderResult(False, "no\nlayer"))

    assert not shelf.make_stills()

    assert shelf.lines == [
        "a-broken: failed: no layer",
        "b-bare: no source found",
        "c-works: stills made",
    ]
    assert [shelf.stills(each) != [] for each in ("a-broken", "b-bare", "c-works")] == [
        False,
        False,
        True,
    ]


def test_the_command_exits_with_1_after_a_failure(
    shelf: Shelf,
    database: Secret,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(shelf.data_dir))
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())
    shelf.folder("bare")
    assert main(["render-design-stills"]) == 0
    assert capsys.readouterr().out == "bare: no source found\n"

    folder = shelf.folder("paper", demo=True)
    command = '{"command": ["no-such-render-program"]}'
    (folder / "render.json").write_text(command, "utf-8")

    assert main(["render-design-stills"]) == 1
    assert "paper: failed: could not start" in capsys.readouterr().out


def test_help_lists_the_command(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "render-design-stills" in capsys.readouterr().out


# 10: one at a time


def test_the_render_waits_for_the_render_lock(shelf: Shelf, demo_video: Path) -> None:
    shelf.folder("paper", demo=True)
    shelf.renderer = CopyRenderer(demo_video)
    running = threading.Thread(target=shelf.make_stills)

    with file_lock(shelf.data_dir / RENDER_LOCK):
        running.start()
        running.join(1)
        assert running.is_alive()
        assert shelf.renderer.rendered == []
    running.join(60)

    assert len(shelf.renderer.rendered) == 1


def test_a_second_run_at_the_same_time_stops(
    shelf: Shelf,
    database: Secret,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(shelf.data_dir))
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())
    shelf.folder("paper", demo=True)

    with file_lock(shelf.data_dir / "design-stills.lock"):
        assert main(["render-design-stills"]) == 1

    captured = capsys.readouterr()
    assert "already running" in captured.err
    assert captured.out == ""


# 11: only own files


def test_pictures_are_served(shelf: Shelf, client: TestClient) -> None:
    entry = shelf.stored("paper", "proposed", name="Paper")
    still = shelf.picture(entry, "still-1.jpg")
    reference = shelf.picture(entry, "a.WEBP", "https://example.com/a")

    (design,) = client.get("/api/designs").json()

    assert sorted(design["pictures"], key=lambda each: each["id"]) == [
        {"id": still.id, "kind": "still", "source": None},
        {"id": reference.id, "kind": "reference", "source": "https://example.com/a"},
    ]
    for picture, kind in ((still, "image/jpeg"), (reference, "image/webp")):
        response = client.get(f"/api/designs/paper/pictures/{picture.id}")
        assert response.status_code == 200
        assert response.headers["content-type"] == kind
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["content-security-policy"] == (
            "default-src 'none'; sandbox"
        )
        assert response.headers["x-content-type-options"] == "nosniff"


def test_only_a_listed_own_file_is_served(
    shelf: Shelf, client: TestClient, database: Secret, tmp_path: Path
) -> None:
    entry = shelf.stored("paper", "proposed")
    other = shelf.stored("other", "proposed")
    hidden = shelf.stored("hidden", "ready")  # without a folder: not listed
    linked = shelf.stored("linked", "proposed")
    own = shelf.picture(entry, "still-1.jpg")
    foreign = shelf.picture(other, "still-1.jpg")
    unlisted = shelf.picture(hidden, "still-1.jpg")
    drawing = shelf.picture(entry, "a.svg")
    missing = shelf.picture(entry, "gone.png")
    pictures = DiskPictureFiles(shelf.data_dir)
    pictures.path("paper", "still", "gone.png").unlink()
    put(tmp_path / "outside" / "still-1.jpg")
    folder = pictures.path("linked", "still", "still-1.jpg").parent
    folder.parent.mkdir(parents=True)
    link_folder(folder, tmp_path / "outside")
    behind_link = shelf.picture(linked, "still-1.jpg")
    climbing = shelf.picture(entry, "b.png")
    with psycopg.connect(database.get_secret_value()) as connection:
        connection.execute(
            "UPDATE design_pictures SET file_name = '../stills/still-1.jpg' "
            "WHERE id = %s",
            [climbing.id],
        )

    def status(design_id: str, picture_id: object) -> int:
        address = f"/api/designs/{design_id}/pictures/{picture_id}"
        response = client.get(address)
        if response.status_code == 404:
            assert response.json() == {"detail": "not found"}
        return response.status_code

    assert status("paper", own.id) == 200
    for design_id, picture_id in (
        ("nothing", own.id),
        ("paper", 999),
        ("paper", "x"),
        ("paper", foreign.id),
        ("hidden", unlisted.id),
        ("paper", drawing.id),
        ("paper", missing.id),
        ("linked", behind_link.id),
        ("paper", climbing.id),
    ):
        assert status(design_id, picture_id) == 404, (design_id, picture_id)


# The owner's changes


def png(colour: str = "navy") -> bytes:
    content = io.BytesIO()
    Image.new("RGB", (4, 4), colour).save(content, "PNG")
    return content.getvalue()


PROPOSAL = {
    "name": "Paper dusk",
    "description": "Flat paper at dusk",
    "look": "flat paper",
    "colours": "dusk blue",
    "lettering": "round",
    "motion": "slow",
    "links": ["https://example.com/ref", " "],
}


def change(client: TestClient, path: str, **sent: Any) -> int:
    return client.post(f"/api/designs{path}", headers=OWNER, **sent).status_code


def listed(client: TestClient) -> dict[str, dict[str, Any]]:
    return {each["id"]: each for each in client.get("/api/designs").json()}


def test_the_owner_proposes_names_and_pictures_a_design(
    shelf: Shelf, client: TestClient
) -> None:
    shelf.folder("paper")
    assert client.post("/api/designs", json=PROPOSAL).status_code == 401

    assert change(client, "", json=PROPOSAL) == 201

    proposed = listed(client)["paper-dusk"]
    assert (proposed["status"], proposed["pictures"]) == ("proposed", [])
    assert proposed["links"] == ["https://example.com/ref"]
    taken = {"name": "PAPER DUSK", "description": "d"}
    assert change(client, "/paper", json=taken) == 409
    assert change(client, "", json=PROPOSAL | {"name": "Paper"}) == 409
    renamed = {"name": "Old paper", "description": " "}
    assert change(client, "/paper", json=renamed) == 200
    assert listed(client)["paper"]["name"] == "Old paper"

    assert change(client, "/paper-dusk/pictures", content=b"<svg/>") == 422
    assert change(client, "/paper-dusk/pictures", content=png()[:30]) == 422
    assert change(client, "/nothing/pictures", content=png()) == 404
    assert change(client, "/paper-dusk/pictures", content=png()) == 201
    (old,) = listed(client)["paper-dusk"]["pictures"]
    path = f"/paper-dusk/pictures/{old['id']}"
    assert change(client, path, content=png("red")) == 200
    (new,) = listed(client)["paper-dusk"]["pictures"]
    assert new["id"] != old["id"]
    shown = client.get(f"/api/designs/paper-dusk/pictures/{new['id']}")
    assert shown.content == png("red")


def test_an_archived_design_is_offered_to_nobody_new(
    shelf: Shelf, client: TestClient
) -> None:
    shelf.folder("paper")
    shelf.folder("chalk")
    offered = OfferedDesigns(DesignFolders(shelf.data_dir), shelf.factory.open_store)

    assert change(client, "/paper/archive") == 200

    assert listed(client)["paper"]["status"] == "archived"
    assert [each.folder.name for each in offered.survey().available] == ["chalk"]
    # Its folder stays, so a serial that uses it goes on.
    assert len(DesignFolders(shelf.data_dir).survey().available) == 2
    assert change(client, "/paper/restore") == 200
    assert listed(client)["paper"]["status"] == "ready"


def test_a_design_a_serial_waits_for_is_not_archived(
    shelf: Shelf, client: TestClient
) -> None:
    brief = {"references": [], **dict.fromkeys(("look", "colours"), "c")}
    brief |= {"lettering": "l", "motion": "m"}
    shelf.stored("paper", "proposed", name="Paper", brief=brief)
    assert change(client, "/paper/build") == 409  # it has no picture
    assert change(client, "/paper/pictures", content=png()) == 201
    assert change(client, "/paper/build") == 202

    response = client.post("/api/designs/paper/archive", headers=OWNER)

    assert response.status_code == 409
    assert response.json() == {"detail": "the design is being made"}


# Building a proposed design


def built(designs: Designs) -> None:
    """The proposed design `paper` with a picture, and its build asked for twice."""
    library = library_of(designs)
    brief = dict.fromkeys(("look", "colours", "lettering", "motion"), "made up")
    with designs.factory.open_store() as store:
        store.design_library.add(
            NewDesignEntry(
                design_id="paper",
                status="proposed",
                name="Paper",
                brief=brief | {"references": []},
            )
        )
    builds = LibraryBuilds(designs.factory.open_store, library, designs.clock)
    editor = LibraryEditor(
        designs.factory.open_store,
        DesignFolders(designs.data_dir),
        DiskPictureFiles(designs.data_dir),
        designs.workshop,
    )
    editor.add_picture("paper", png(), source="https://example.com/a")
    job, made = builds.start("paper")
    assert made
    assert builds.start("paper") == (job, False)


def job_status(designs: Designs) -> str:
    with designs.factory.open_store() as store:
        (job,) = store.design_jobs.list_all()
    return job.status


def test_an_approved_build_is_ready_under_the_same_entry(designs: Designs) -> None:
    built(designs)

    designs.work()
    while job_status(designs) == "asking":
        designs.answer()

    (design,) = library_of(designs).designs()
    assert (design.design_id, design.name, design.status) == ("paper", "Paper", "ready")
    kinds = [picture.kind for picture in design.pictures]
    assert (kinds.count("still"), kinds.count("reference")) == (6, 1)


def test_a_rejected_build_archives_the_proposal(designs: Designs) -> None:
    built(designs)

    designs.work()
    designs.answer("reject")

    (design,) = library_of(designs).designs()
    assert design.status == "archived"
    with designs.factory.open_store() as store:
        assert store.design_jobs.open_for_design("paper") is None
