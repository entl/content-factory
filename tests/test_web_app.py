"""The built web UI as `serve` serves it, with a made-up build in a folder."""

import mimetypes
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ready_line import ready_data_folder
from starlette.testclient import TestClient
from test_api_app import FOREIGN, OWNER, SECRET, asked, web
from test_api_media import link_folder, put
from test_api_reads_and_writes import Api
from test_serve import TESTS, served, wait_until

from content_factory.settings import Secret

PAGE = b"<!doctype html><title>the app</title>"
SCRIPT = "/assets/app.js"
STYLES = "/assets/app.css"


@pytest.fixture
def api(database: Secret, tmp_path: Path) -> Api:
    return Api(database, tmp_path)


@pytest.fixture
def build(tmp_path: Path) -> Path:
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_bytes(PAGE)
    (folder / "assets" / "app.js").write_bytes(b"export {}")
    (folder / "assets" / "app.css").write_bytes(b"body {}")
    put(tmp_path / "outside" / "secret.txt")
    link_folder(folder / "away", tmp_path / "outside")
    return folder


@pytest.fixture
def client(api: Api, build: Path) -> Iterator[TestClient]:
    with web(api, web_dir=build) as client:
        yield client


@pytest.mark.parametrize(
    "path", ["/", "/inbox", "/inbox/", "/nonsense", "/a/b", "/.env", "/index.html"]
)
def test_pages_are_the_app(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert (response.status_code, response.content) == (200, PAGE)
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-content-type-options"] == "nosniff"
    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy


def test_head_and_other_methods(client: TestClient) -> None:
    head = client.head("/inbox")
    assert (head.status_code, head.content) == (200, b"")
    assert client.post("/inbox", headers=OWNER).status_code == 405
    assert client.post("/inbox").status_code == 401


@pytest.mark.parametrize(
    ("path", "content_type"), [(SCRIPT, "text/javascript"), (STYLES, "text/css")]
)
def test_types_do_not_come_from_the_system(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    content_type: str,
) -> None:
    def as_text(*args: object, **kwargs: object) -> tuple[str, None]:
        return "text/plain", None

    monkeypatch.setattr(mimetypes, "guess_type", as_text)
    for suffix in (".js", ".css"):
        monkeypatch.setitem(mimetypes.types_map, suffix, "text/plain")
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"] == f"{content_type}; charset=utf-8"
    assert "content-security-policy" in response.headers


@pytest.mark.parametrize("path", ["/assets/missing.js", "/favicon.ico"])
def test_a_missing_file_is_404(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert (response.status_code, response.json()) == (404, {"detail": "not found"})


@pytest.mark.parametrize("path", ["/api", "/api/nonsense", "/api/assets/app.js"])
def test_unknown_api_paths_stay_json(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"


@pytest.mark.parametrize(
    "path",
    [
        "/../outside/secret.txt",
        "/assets/../../outside/secret.txt",
        "/assets/..\\..\\outside\\secret.txt",
        "//host/share/secret.txt",
        "/C:/secret.txt",
        "/assets/app.js:x",
        "/away/secret.txt",
        "/..",
    ],
)
def test_nothing_outside_the_build_is_read(api: Api, build: Path, path: str) -> None:
    host = [(b"host", b"127.0.0.1:8765")]
    assert asked(api, path, host, web_dir=build) == (404, b'{"detail":"not found"}')


@pytest.mark.parametrize("foreign", FOREIGN)
@pytest.mark.parametrize("path", ["/", SCRIPT])
def test_foreign_pages_get_nothing(
    client: TestClient, foreign: dict[str, str], path: str
) -> None:
    refused = client.get(path, headers=foreign)
    assert (refused.status_code, refused.json()) == (403, {"detail": "refused"})


def test_without_a_build_only_the_api_answers(api: Api, tmp_path: Path) -> None:
    with web(api, web_dir=tmp_path / "nothing") as client:
        for path in ("/", "/inbox", SCRIPT):
            assert client.get(path).status_code == 404
        assert client.get("/api/board").status_code == 200


def test_a_later_build_is_picked_up(api: Api, tmp_path: Path) -> None:
    folder = tmp_path / "later"
    with web(api, web_dir=folder) as client:
        assert client.get("/").status_code == 404
        folder.mkdir()
        (folder / "index.html").write_bytes(PAGE)
        assert client.get("/").content == PAGE


@pytest.fixture
def settings(database: Secret, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())
    monkeypatch.setenv("DATA_DIR", str(ready_data_folder(tmp_path / "data")))
    monkeypatch.setenv("API_OWNER_SECRET", SECRET)
    monkeypatch.setenv("PYTHONUNBUFFERED", "1")


@pytest.mark.usefixtures("settings")
def test_serve_without_a_build_says_how_to_make_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_WEB_DIR", str(tmp_path / "nothing"))
    with served(tmp_path) as running:
        assert "`npm ci` and `npm run build`" in running.output()
        assert running.request("GET", "/api/board")["serials"] == []
        assert running.interrupt() == 0, running.output()


@pytest.mark.usefixtures("settings")
def test_an_idea_reaches_the_board_of_the_served_factory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build: Path
) -> None:
    monkeypatch.setenv("FAKE_WEB_DIR", str(build))
    stream = tmp_path / "events"
    worker = (str(TESTS / "fake_worker.py"), str(tmp_path))
    with served(tmp_path, *worker) as running:
        assert "not built" not in running.output()
        listener = subprocess.Popen(
            [sys.executable, str(TESTS / "serve_client.py"), "listen"]
            + [str(running.port), str(stream)]
        )

        def events() -> int:
            return stream.read_bytes().count(b"changed") if stream.exists() else 0

        def serials() -> Any:
            return running.request("GET", "/api/board")["serials"]

        try:
            wait_until(lambda: events() > 0)
            posted = running.request("POST", "/api/inbox", {"text": "a fox"})
            wait_until(lambda: bool(running.request("GET", "/api/decisions")))
            (serial,) = serials()
            assert serial["slug"] == posted["slug"]
            assert serial["waiting"]["kind"] == "decision"

            before = events()
            (decision,) = running.request("GET", "/api/decisions")
            path = f"/api/decisions/{decision['id']}/answer"
            running.request("POST", path, {"answer": "approve"})
            wait_until(lambda: any(e["current_step"] for e in serials()[0]["episodes"]))
            wait_until(lambda: events() > before)
            assert serials()[0]["status"] == "production"

            assert running.interrupt() == 0, running.output()
            assert listener.wait(timeout=10) == 0
        finally:
            listener.kill()
