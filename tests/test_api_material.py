"""A decision's material and the drafts to confirm, as the API serves them."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient
from test_api_app import OWNER, answer, web
from test_api_media import link_folder, put
from test_api_reads_and_writes import IDEA, Api

from content_factory.api import material_library
from content_factory.pipeline.ports import SafetyResult
from content_factory.settings import Secret
from content_factory.storage.records import (
    NewDecision,
    NewEpisode,
    NewPublication,
    NewSerial,
)


@pytest.fixture
def api(database: Secret, tmp_path: Path) -> Api:
    return Api(database, tmp_path)


@pytest.fixture
def client(api: Api) -> Iterator[TestClient]:
    with web(api) as client:
        yield client


@pytest.fixture
def data(api: Api, tmp_path: Path) -> Path:
    """A material folder `work`, with files that may and may not be served."""
    data = api.factory.data_dir
    for name in (
        "work/notes.md",
        "work/public/a.PNG",
        "work/public/voice.mp3",
        "work/out/episode.mp4",
        "work/page.html",
        "work/image.svg",
        "work/state.json",
        "work/.env",
        "work/.cache/a.txt",
        "work/run/state.txt",
        "work/RUN2/RUN/frame.png",
        "work/kit/Node_Modules/logo.png",
        "sibling.md",
    ):
        put(data / name)
    (data / "empty").mkdir()
    (data / "blank.md").write_bytes(b"")
    put(tmp_path / "outside" / "secret.txt")
    link_folder(data / "work" / "away", tmp_path / "outside")
    return data


def about(api: Api, material: str | None) -> str:
    """The address of the material of a new decision."""
    with api.factory.open_store() as store:
        opened = store.decisions.open(
            NewDecision(kind="escalation", subject="x", reason="y", material=material)
        )
    return f"/api/decisions/{opened.id}/material"


def listed(client: TestClient, api: Api, material: str | None) -> Any:
    response = client.get(about(api, material))
    assert response.status_code == 200
    return response.json()


def paths(listing: Any) -> list[str]:
    return [each["path"] for each in listing["files"]]


def test_listing(client: TestClient, api: Api, data: Path) -> None:
    folder = listed(client, api, "work")
    assert (folder["state"], folder["truncated"]) == ("found", False)
    assert [(each["path"], each["content_type"]) for each in folder["files"]] == [
        ("image.svg", None),
        ("notes.md", "text/plain; charset=utf-8"),
        ("out/episode.mp4", "video/mp4"),
        ("page.html", None),
        ("public/a.PNG", "image/png"),
        ("public/voice.mp3", "audio/mpeg"),
        ("state.json", None),
    ]
    assert listed(client, api, "work/notes.md") == {
        "state": "found",
        "files": [
            {
                "path": "notes.md",
                "size": 7,
                "content_type": "text/plain; charset=utf-8",
            }
        ],
        "truncated": False,
    }
    for material, state in (
        (None, "none"),
        ("work/missing.md", "missing"),
        ("empty", "empty"),
        ("blank.md", "empty"),
        ("work/run", "missing"),
        ("work/.cache/a.txt", "missing"),
        ("work/away", "missing"),
    ):
        expected = {"state": state, "files": [], "truncated": False}
        assert listed(client, api, material) == expected, material
    assert client.get("/api/decisions/999/material").status_code == 404
    assert client.get("/api/decisions/999/material/a.md").status_code == 404


def test_a_long_folder_is_cut_short(
    client: TestClient, api: Api, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(material_library, "ENTRY_LIMIT", 2)
    for name in ("a.md", "b.md", "c.md"):
        put(data / "many" / name)
    listing = listed(client, api, "many")
    assert (listing["truncated"], paths(listing)) == (True, ["a.md", "b.md"])
    address = about(api, "many")
    assert client.get(f"{address}/c.md").status_code == 404


def test_file(client: TestClient, api: Api, data: Path) -> None:
    address = about(api, "work")
    text = client.get(f"{address}/notes.md")
    assert (text.status_code, text.content) == (200, b"content")
    assert text.headers["content-type"] == "text/plain; charset=utf-8"
    part = client.get(f"{address}/out/episode.mp4", headers={"Range": "bytes=1-3"})
    assert (part.status_code, part.content) == (206, b"ont")
    for response in (text, part):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "no-cache"
        policy = response.headers["content-security-policy"]
        assert policy == "default-src 'none'; sandbox"
    single = client.get(f"{about(api, 'work/notes.md')}/notes.md")
    assert single.content == b"content"


@pytest.mark.parametrize(
    ("material", "path"),
    [
        ("work", "%2e%2e/sibling.md"),
        ("work", "public/%2e%2e/notes.md"),
        ("work", "public%5Ca.PNG"),
        ("work", "C:/sibling.md"),
        ("work", "%2Fnotes.md"),
        ("work/notes.md", "%2e%2e/sibling.md"),
        ("work/public/a.PNG", "voice.mp3"),
        ("work", "run/state.txt"),
        ("work", "RUN/state.txt"),
        ("work", "RUN2/RUN/frame.png"),
        ("work", "kit/Node_Modules/logo.png"),
        ("work", ".env"),
        ("work", ".cache/a.txt"),
        ("work", "page.html"),
        ("work", "image.svg"),
        ("work", "state.json"),
        ("work", "away/secret.txt"),
        ("work/away/secret.txt", "secret.txt"),
        ("work/run/state.txt", "state.txt"),
    ],
)
def test_refusals(
    client: TestClient, api: Api, data: Path, material: str, path: str
) -> None:
    response = client.get(f"{about(api, material)}/{path}")
    assert (response.status_code, response.json()) == (404, {"detail": "not found"})


def test_material_that_became_a_link(
    client: TestClient, api: Api, data: Path, tmp_path: Path
) -> None:
    put(data / "serial" / "scripts" / "secret.txt")
    addresses = [about(api, "serial/scripts"), about(api, "serial/scripts/secret.txt")]
    assert client.get(f"{addresses[0]}/secret.txt").status_code == 200
    # The material itself in the first, a folder above it in the second.
    (data / "serial").rename(data / "moved")
    (data / "serial").mkdir()
    link_folder(data / "serial" / "scripts", tmp_path / "outside")
    for address in addresses:
        assert client.get(address).json()["state"] == "missing"
        assert client.get(f"{address}/secret.txt").status_code == 404


def test_both_materials_of_the_pipeline_are_read_and_answered(
    client: TestClient, api: Api
) -> None:
    refusal = SafetyResult(False, "a problem")
    api.factory.world.answers["safety"] = [refusal]
    client.post("/api/inbox", json={"text": IDEA}, headers=OWNER)
    for kind, expected in (("escalation", IDEA), ("approval", "# Vision")):
        api.work_once()
        (decision,) = client.get("/api/decisions").json()
        assert decision["kind"] == kind
        address = f"/api/decisions/{decision['id']}/material"
        (file,) = client.get(address).json()["files"]
        assert expected in client.get(f"{address}/{file['path']}").text
        assert answer(client, decision["id"], answer="approve").json()["recorded"]
    assert client.get("/api/decisions").json() == []


def test_confirming_a_draft(client: TestClient, api: Api) -> None:
    with api.factory.open_store() as store:
        serial = store.serials.add(NewSerial(slug="fox", status="finished"))
        episode = store.episodes.add(
            NewEpisode(serial_id=serial.id, number=1, status="draft_sent")
        )
        draft = store.publications.record_draft(
            NewPublication(episode_id=episode.id, platform="tiktok")
        )

    def stored() -> tuple[Any, str]:
        with api.factory.open_store() as store:
            publication = store.publications.get(draft.id)
            found = store.episodes.get_by_id(episode.id)
        assert publication is not None and found is not None
        return publication.published_at, found.status

    assert client.get("/api/publications/unconfirmed").json() == [
        {
            "publication_id": draft.id,
            "platform": "tiktok",
            "serial_slug": "fox",
            "episode_number": 1,
        }
    ]
    confirm = f"/api/publications/{draft.id}/confirm"
    assert client.post(confirm).status_code == 401
    assert stored() == (None, "draft_sent")

    assert client.post(confirm, headers=OWNER).status_code == 200
    first = stored()
    assert first[0] is not None and first[1] == "published"
    assert client.post(confirm, headers=OWNER).status_code == 200
    assert stored() == first
    assert client.get("/api/publications/unconfirmed").json() == []
    for unknown in ("999", "0", "99999999999999999999"):
        path = f"/api/publications/{unknown}/confirm"
        assert client.post(path, headers=OWNER).status_code == 404, unknown
