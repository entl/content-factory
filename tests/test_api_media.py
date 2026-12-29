"""Which files of an episode may be served."""

import sys
from pathlib import Path

import pytest
from pipeline_fakes import KeptConnections

from content_factory.api.media import MediaLibrary
from content_factory.settings import Secret
from content_factory.storage.records import NewEpisode, NewSerial


def link_folder(link: Path, target: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def put(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"content")


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    episodes = data / "serials" / "fox" / "episodes"
    for name in (
        "ep-01/out/episode.mp4",
        "ep-01/public/a.PNG",
        "ep-01/page.html",
        "ep-01/image.svg",
        "ep-01/run/state.json",
        "ep-01/run/frame.png",
        "ep-01/kit/node_modules/logo.png",
        "ep-02/out/episode.mp4",
    ):
        put(episodes / name)
    put(tmp_path / "outside" / "secret.mp4")
    link_folder(episodes / "ep-01" / "away", tmp_path / "outside")
    link_folder(episodes / "ep-01" / "other", episodes / "ep-02")
    return data


@pytest.fixture
def library(database: Secret, data_dir: Path) -> MediaLibrary:
    store = KeptConnections(database)
    with store() as opened:
        serial = opened.serials.add(NewSerial(slug="fox", status="production"))
        for number in (1, 2, 3):
            opened.episodes.add(
                NewEpisode(serial_id=serial.id, number=number, status="production")
            )
    return MediaLibrary(store, data_dir)


def test_lists_only_media_and_follows_no_link(library: MediaLibrary) -> None:
    found = library.files("fox", 1)
    assert found is not None
    assert [(each.path, each.size, each.content_type) for each in found] == [
        ("out/episode.mp4", 7, "video/mp4"),
        ("public/a.PNG", 7, "image/png"),
    ]
    assert library.files("fox", 3) == []
    assert library.files("fox", 4) is None
    assert library.files("owl", 1) is None


def test_finds_a_file_of_the_episode(library: MediaLibrary, data_dir: Path) -> None:
    served = library.find("fox", 1, "out/episode.mp4")
    assert served is not None
    assert served.content_type == "video/mp4"
    assert served.path.samefile(data_dir / "serials/fox/episodes/ep-01/out/episode.mp4")


@pytest.mark.parametrize(
    "path",
    [
        "",
        ".",
        "..",
        "../ep-02/out/episode.mp4",
        "out/../out/episode.mp4",
        "out//episode.mp4",
        "out/./episode.mp4",
        "/out/episode.mp4",
        "C:/out/episode.mp4",
        "//host/share/a.mp4",
        "out\\episode.mp4",
        "out/episode.mp4:x",
        "out/episode.mp4\0",
        "out/missing.mp4",
        "out",
        "run/state.json",
        "run/frame.png",
        "RUN/frame.png",
        "run./frame.png",
        "kit/node_modules/logo.png",
        "page.html",
        "image.svg",
        "away/secret.mp4",
        "other/out/episode.mp4",
        "x" * 40000 + ".mp4",
    ],
)
def test_refuses(library: MediaLibrary, path: str) -> None:
    assert library.find("fox", 1, path) is None


def test_refuses_an_episode_folder_that_is_a_link(
    library: MediaLibrary, data_dir: Path
) -> None:
    episodes = data_dir / "serials" / "fox" / "episodes"
    link_folder(episodes / "ep-03", episodes / "ep-02")
    assert library.find("fox", 3, "out/episode.mp4") is None
    assert library.files("fox", 3) is None


@pytest.mark.parametrize(
    "target", ["../ep-02/out/episode.mp4", "../../../../../outside/secret.mp4"]
)
def test_refuses_a_file_link_leading_away(
    library: MediaLibrary, data_dir: Path, target: str
) -> None:
    folder = data_dir / "serials" / "fox" / "episodes" / "ep-01"
    try:
        (folder / "linked.mp4").symlink_to(folder / target)
    except OSError:
        pytest.skip("this account may not make file links")
    assert library.find("fox", 1, "linked.mp4") is None
    found = library.files("fox", 1)
    assert found is not None
    assert "linked.mp4" not in [each.path for each in found]
