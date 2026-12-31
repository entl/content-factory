"""The web layer, in process: who is let through and what the endpoints answer."""

import asyncio
import logging
from collections.abc import Iterator, MutableMapping
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_api_media import link_folder, put
from test_api_reads_and_writes import IDEA, Api, seeded
from test_idea_to_bible import add_design

from content_factory.api.app import build_app
from content_factory.api.web_build import WebBuild
from content_factory.collection.status import CollectionStatus
from content_factory.collection.store import DiskCollectionStore
from content_factory.errors import StorageError
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.production.episode import serial_slug
from content_factory.settings import Secret
from content_factory.storage.records import NewEpisode, NewSerial

SECRET = "owner-secret-" + "x" * 32
BASE = "http://127.0.0.1:8765"
OWNER = {"Authorization": f"Bearer {SECRET}"}
MEDIA = "/api/serials/fox/episodes/1/media"


@pytest.fixture
def api(database: Secret, tmp_path: Path) -> Api:
    return Api(database, tmp_path)


def web(api: Api, secret: str | None = SECRET, **changes: Any) -> TestClient:
    store = changes.pop("open_store", api.factory.open_store)
    data_dir = api.factory.data_dir
    built = build_app(
        open_store=store,
        data_dir=data_dir,
        intake=IdeaIntake(store, IdeaFiles(data_dir)),
        decisions=api.factory.decisions,
        owner_secret=None if secret is None else Secret(secret),
        port=8765,
        worker_state=lambda: api.worker,
        clock=api.factory.clock,
        web=WebBuild(changes.pop("web_dir", data_dir / "no-web-build")),
        monthly_credits=changes.pop("monthly_credits", None),
        scheduled_analysis=changes.pop("scheduled_analysis", True),
        collection=changes.pop(
            "collection",
            CollectionStatus(
                [], DiskCollectionStore(data_dir), api.factory.clock, None
            ),
        ),
    )
    return TestClient(built.app, base_url=BASE)


@pytest.fixture
def client(api: Api) -> Iterator[TestClient]:
    with web(api) as client:
        yield client


def answer(client: TestClient, decision_id: int, **body: str) -> Any:
    return client.post(f"/api/decisions/{decision_id}/answer", json=body, headers=OWNER)


def open_decision(client: TestClient, api: Api) -> Any:
    client.post("/api/inbox", json={"text": IDEA}, headers=OWNER)
    api.work_once()
    (decision,) = client.get("/api/decisions").json()
    return decision


def test_idea_and_answer_reach_the_pipeline(client: TestClient, api: Api) -> None:
    posted = client.post("/api/inbox", json={"text": IDEA}, headers=OWNER)
    assert (posted.status_code, posted.json()["status"]) == (201, "inbox")
    api.work_once()

    (decision,) = client.get("/api/decisions").json()
    board = client.get("/api/board").json()
    assert board["worker"] == "running"
    (serial,) = board["serials"]
    assert serial["slug"] == posted.json()["slug"]
    assert serial["waiting"] == {
        "kind": "decision",
        "decision_id": decision["id"],
        "subject": decision["subject"],
    }

    answered = answer(client, decision["id"], answer="approve")
    assert answered.json()["recorded"] is True
    assert answered.json()["decision"]["answered_via"] == "ui"
    api.work_once()

    (serial,) = client.get("/api/board").json()["serials"]
    assert serial["status"] == "production"
    assert client.get(f"/api/decisions/{decision['id']}").json()["answer"] == "approve"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer " + "y" * 45},
        {"Authorization": "Bearer пароль".encode()},
    ],
)
@pytest.mark.parametrize("configured", [SECRET, None])
def test_stranger_changes_nothing(
    api: Api, headers: dict[str, Any], configured: str | None
) -> None:
    expected = 401 if configured else 403
    with web(api, configured) as client:
        refused = client.post("/api/inbox", json={"text": IDEA}, headers=headers)
        assert refused.status_code == expected
        assert client.get("/api/inbox").json() == []
        assert not (api.factory.data_dir / "memory").exists()
        api.ideas.post(IDEA)
        api.work_once()
        (decision,) = client.get("/api/decisions").json()
        path = f"/api/decisions/{decision['id']}/answer"
        for response in (
            client.post(path, json={"answer": "approve"}, headers=headers),
            client.post(path, content=b"not json", headers=headers),
            client.post("/api/decisions/999/answer", headers=headers),
        ):
            assert response.status_code == expected
        assert client.get("/api/decisions").json() == [decision]


def test_statuses_of_writes(client: TestClient, api: Api) -> None:
    decision = open_decision(client, api)
    again = client.post("/api/inbox", json={"text": f"  {IDEA}\r\n"}, headers=OWNER)
    assert (again.status_code, again.json()["status"]) == (200, "started")
    for body in ({"text": " "}, {"text": "x" * 4001}, {"text": "a\0"}, {}):
        response = client.post("/api/inbox", json=body, headers=OWNER)
        assert response.status_code == 422, body
    broken = client.post(
        "/api/inbox",
        content=b'{"text": "a\\ud800"}',
        headers=OWNER | {"Content-Type": "application/json"},
    )
    assert broken.status_code == 422

    changes = answer(client, decision["id"], answer="request_changes")
    assert changes.status_code == 422
    assert client.get("/api/decisions").json() == [decision]
    assert answer(client, decision["id"], answer="maybe").status_code == 422
    assert answer(client, 999, answer="approve").status_code == 404
    stored = answer(
        client, decision["id"], answer="request_changes", instructions="more foxes"
    )
    assert stored.json()["decision"]["instructions"] == "more foxes"
    second = answer(client, decision["id"], answer="approve")
    assert (second.status_code, second.json()["recorded"]) == (200, False)
    assert second.json()["decision"]["answer"] == "request_changes"


def test_other_text_under_the_slug_is_409(client: TestClient, api: Api) -> None:
    IdeaFiles(api.factory.data_dir).save(f"{serial_slug(IDEA)}-p", "something else")
    posted = client.post("/api/inbox", json={"text": IDEA}, headers=OWNER)
    assert posted.status_code == 409


def test_reads_with_nothing_stored(client: TestClient) -> None:
    assert client.get("/api/board").json() == {"worker": "running", "serials": []}
    assert client.get("/api/decisions").json() == []
    assert client.get("/api/inbox").json() == []
    for path in (
        "/api/serials/fox",
        "/api/serials/fox/episodes/1",
        "/api/serials/fox/episodes/99999999999999999999",
        "/api/decisions/1",
        "/api/decisions/99999999999999999999",
        MEDIA,
        f"{MEDIA}/out/episode.mp4",
        "/api/nothing",
    ):
        assert client.get(path).status_code == 404, path
    assert client.get("/api/decisions/one").status_code == 422
    for path in ("/docs", "/redoc"):
        assert client.get(path).status_code == 404
    assert client.get("/api/openapi.json").status_code == 200


def test_reads_with_data(client: TestClient, api: Api) -> None:
    seeded(api)
    (serial,) = client.get("/api/board").json()["serials"]
    assert serial["episodes"][1]["waiting"] == {"kind": "paused"}
    assert [run["step"] for run in serial["episodes"][1]["activity"]] == [
        "sfx",
        "animation",
    ]
    detail = client.get("/api/serials/fox")
    assert detail.json()["step_runs"][0]["step"] == "vision"
    assert "raw result" not in detail.text
    episode = client.get("/api/serials/fox/episodes/2").json()
    assert episode["publications"][0]["platform"] == "tiktok"
    assert (episode["draft_attempt"], episode["render"]) == (None, None)
    api.ideas.post(IDEA)
    (idea,) = client.get("/api/inbox").json()
    assert (idea["text"], idea["current_step"]["step"]) == (IDEA, "idea")


@pytest.fixture
def episode(api: Api, tmp_path: Path) -> Path:
    with api.factory.open_store() as store:
        serial = store.serials.add(NewSerial(slug="fox", status="production"))
        store.episodes.add(
            NewEpisode(serial_id=serial.id, number=1, status="production")
        )
    folder = api.factory.data_dir / "serials" / "fox" / "episodes" / "ep-01"
    (folder / "out").mkdir(parents=True)
    (folder / "out" / "episode.mp4").write_bytes(b"0123456789")
    put(folder / "run" / "state.json")
    put(folder / "page.html")
    put(tmp_path / "outside" / "secret.mp4")
    link_folder(folder / "away", tmp_path / "outside")
    return folder


def test_media(client: TestClient, episode: Path) -> None:
    (listed,) = client.get(MEDIA).json()
    assert listed == {
        "path": "out/episode.mp4",
        "size": 10,
        "content_type": "video/mp4",
    }
    served = client.get(f"{MEDIA}/out/episode.mp4")
    assert (served.status_code, served.content) == (200, b"0123456789")
    assert served.headers["content-type"] == "video/mp4"
    assert served.headers["x-content-type-options"] == "nosniff"

    part = client.get(f"{MEDIA}/out/episode.mp4", headers={"Range": "bytes=2-5"})
    assert (part.status_code, part.content) == (206, b"2345")
    assert part.headers["content-range"] == "bytes 2-5/10"
    past = client.get(f"{MEDIA}/out/episode.mp4", headers={"Range": "bytes=50-"})
    assert past.status_code == 416
    assert past.headers["x-content-type-options"] == "nosniff"


def asked(
    api: Api, path: str, headers: list[tuple[bytes, bytes]], **changes: Any
) -> Any:
    """A GET handed to the application as written: a client would tidy `..`."""
    client = web(api, **changes)
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b""}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": b"",
        "headers": headers,
    }

    async def call() -> None:
        await client.app(scope, receive, send)

    asyncio.run(call())
    return sent[0]["status"], b"".join(each.get("body", b"") for each in sent[1:])


@pytest.mark.parametrize(
    "path",
    [
        "../ep-01/out/episode.mp4",
        "out/../out/episode.mp4",
        "/etc/passwd",
        "//host/share/a.mp4",
        "out\\episode.mp4",
        "away/secret.mp4",
        "",
    ],
)
def test_media_refusals(api: Api, episode: Path, path: str) -> None:
    host = [(b"host", b"127.0.0.1:8765")]
    assert asked(api, f"{MEDIA}/{path}", host) == (404, b'{"detail":"not found"}')


@pytest.mark.parametrize(
    "path",
    [
        "%2E%2E/ep-01/out/episode.mp4",
        "out/%2e%2e/out/episode.mp4",
        "%2Fetc/passwd",
        "out%5Cepisode.mp4",
        "out/episode.mp4%00",
        "out/episode.mp4%3Ax",
    ],
)
def test_encoded_media_refusals(client: TestClient, episode: Path, path: str) -> None:
    assert client.get(f"{MEDIA}/{path}").status_code == 404


FOREIGN = [
    {"Host": "evil.example:8765"},
    {"Host": "127.0.0.1:8766"},
    {"Origin": "http://evil.example"},
    {"Origin": "null"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
]


# The check does not look at the path, so each foreign header goes to one path and
# each kind of path gets one foreign header.
@pytest.mark.parametrize(
    ("method", "path", "foreign"),
    [
        *(("POST", "/api/inbox", foreign) for foreign in FOREIGN),
        *(
            ("GET", path, FOREIGN[0])
            for path in (
                "/api/board",
                f"{MEDIA}/out/episode.mp4",
                "/api/events",
                "/nothing",
            )
        ),
    ],
)
def test_foreign_pages_are_refused(
    client: TestClient,
    episode: Path,
    foreign: dict[str, str],
    method: str,
    path: str,
) -> None:
    refused = client.request(method, path, headers=OWNER | foreign, json={"text": IDEA})
    assert (refused.status_code, refused.json()) == (403, {"detail": "refused"})
    assert "access-control-allow-origin" not in refused.headers
    assert refused.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/inbox").json() == []


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765"])
def test_own_origins_are_let_through(client: TestClient, host: str) -> None:
    headers = {"Host": host, "Origin": f"http://{host}", "Sec-Fetch-Site": "none"}
    response = client.get("/api/board", headers=headers)
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_websockets_are_refused(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/events"):
        pass


def test_unreachable_database(api: Api, caplog: pytest.LogCaptureFixture) -> None:
    def broken() -> Any:
        raise StorageError("database error: detail")

    with web(api, open_store=broken) as client:
        response = client.get("/api/board")
    assert response.status_code == 503
    assert response.json() == {"detail": "the database cannot be used"}
    assert "StorageError" in caplog.text
    assert "detail" not in caplog.text


def test_secret_appears_nowhere(
    client: TestClient,
    api: Api,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    decision = open_decision(client, api)
    responses = [
        client.post("/api/inbox", json={"text": "another"}, headers=OWNER),
        client.post("/api/inbox", json={"text": " "}, headers=OWNER),
        client.post("/api/inbox", json={"text": 1}, headers=OWNER),
        answer(client, decision["id"], answer="approve"),
        client.post("/api/inbox", json={}, headers={"Authorization": SECRET}),
        client.get("/api/openapi.json"),
    ]
    shown = "".join(each.text + str(each.headers) for each in responses)
    out, err = capfd.readouterr()
    assert SECRET not in shown + caplog.text + out + err


def test_event_stream(api: Api) -> None:
    """Below the test client, which would wait for the end of the response."""
    app = web(api).app

    async def scenario() -> None:
        sent: asyncio.Queue[MutableMapping[str, Any]] = asyncio.Queue()
        gone = asyncio.Event()

        async def receive() -> dict[str, Any]:
            await gone.wait()
            return {"type": "http.disconnect"}

        scope = {
            "type": "http",
            "asgi": {"spec_version": "2.3"},
            "method": "GET",
            "path": "/api/events",
            "query_string": b"",
            "headers": [(b"host", b"127.0.0.1:8765")],
        }

        async def call() -> None:
            await app(scope, receive, sent.put)

        request = asyncio.create_task(call())
        async with asyncio.timeout(30):
            start = await sent.get()
            assert start["status"] == 200
            assert (b"content-type", b"text/event-stream; charset=utf-8") in start[
                "headers"
            ]
            assert (await sent.get())["body"] == b"event: changed\ndata: \n\n"
            await asyncio.to_thread(api.ideas.post, IDEA)
            assert (await sent.get())["body"] == b"event: changed\ndata: \n\n"
            gone.set()
            await request

    asyncio.run(scenario())


def test_an_approval_may_choose_another_design(api: Api) -> None:
    for design in ("v6", "w7"):
        add_design(api.factory.data_dir, design)
    api.factory.submit()
    api.factory.run()
    (question,) = api.factory.open_decisions()
    path = f"/api/decisions/{question.id}"

    with web(api) as client:
        choice = client.get(f"{path}/designs", headers=OWNER).json()
        gone = {"answer": "approve", "design": "gone"}
        refused = client.post(f"{path}/answer", headers=OWNER, json=gone)
        assert api.factory.open_decisions() == [question]
        other = {"answer": "approve", "design": "w7"}
        taken = client.post(f"{path}/answer", headers=OWNER, json=other)
        late = client.post(f"{path}/answer", headers=OWNER, json=gone)

    assert (choice["selected"], choice["suggested"]) == ("v6", None)
    assert [each["id"] for each in choice["options"]] == ["v6", "w7"]
    assert refused.status_code == 409
    assert refused.json() == {"detail": "the design gone is no longer available"}
    assert taken.status_code == 200
    assert late.status_code == 200  # the first answer wins
    api.factory.run()
    (again,) = api.factory.open_decisions()
    assert "Design: w7." in again.reason
    assert api.factory.world.calls("write") == []
