"""Which files of a decision's material reach the owner, and how."""

import shutil
import sys
from pathlib import Path

import pytest
from fake_telegram import Failure, FakeTelegram, Sent, World, broken, units
from test_decisions import link_folder

LIMIT = 50_000_000


def methods(telegram: FakeTelegram) -> list[str]:
    return [each.method for each in telegram.sent]


def last(telegram: FakeTelegram) -> Sent:
    message = telegram.sent[-1]
    assert list(message.buttons) == ["Approve", "Reject", "Request changes"]
    return message


def sparse(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as file:
        file.truncate(size)


@pytest.mark.parametrize(
    "name, method",
    [
        ("a/notes.md", "sendMessage"),
        ("a/notes.TXT", "sendMessage"),
        ("a/still.PNG", "sendPhoto"),
        ("a/still.webp", "sendPhoto"),
        ("a/preview.Mp4", "sendVideo"),
    ],
)
def test_each_type_has_its_method(name: str, method: str, world: World) -> None:
    world.write_file(name, b"the content")
    world.open(material=name)

    world.run()

    sent = world.server.sent[0]
    assert methods(world.server) == [method, "sendMessage"]
    if method == "sendMessage":
        assert sent.text == f"{name}\n\nthe content"
    else:
        assert (sent.text, sent.content) == (name, b"the content")
        assert sent.file_name == Path(name).name
    assert "Not sent" not in last(world.server).text


@pytest.mark.parametrize("characters, messages", [(2500, 2), (5000, 3)])
def test_a_long_text_arrives_complete(
    characters: int, messages: int, world: World
) -> None:
    text = "😀" * characters
    world.write_file("long.txt", b"\xef\xbb\xbf" + text.encode())
    world.open(material="long.txt")

    world.run()

    *pieces, _ = world.server.sent
    assert len(pieces) == messages
    heading = "long.txt\n\n"
    assert all(each.text.startswith(heading) for each in pieces)
    assert "".join(each.text.removeprefix(heading) for each in pieces) == text
    assert all(units(each.text) <= 4096 for each in pieces)


def test_a_very_long_text_is_a_document(world: World) -> None:
    content = b"line\n" * 3000
    world.write_file("long.md", content)
    world.open(material="long.md")

    world.run()

    document = world.server.sent[0]
    assert methods(world.server) == ["sendDocument", "sendMessage"]
    assert document.content == content


@pytest.mark.parametrize("refused", [False, True], ids=["over 10 MB", "refused"])
def test_an_image_that_cannot_be_a_photo_is_a_document(
    refused: bool, world: World
) -> None:
    sparse(world.data_dir / "a.jpg", 100 if refused else 10_000_001)
    if refused:
        world.server.always["sendPhoto"] = Failure(status=400)
    world.open(material="a.jpg")

    world.run()

    assert methods(world.server) == ["sendDocument", "sendMessage"]


@pytest.mark.parametrize(
    "name, size, why",
    [
        ("gone.png", None, "missing"),
        ("a.zip", 10, "unsupported"),
        ("big.mp4", LIMIT, "50 MB or more"),
        ("latin.txt", 0, "unsupported"),
    ],
)
def test_what_cannot_be_sent_is_named(
    name: str, size: int | None, why: str, world: World
) -> None:
    if name == "latin.txt":
        world.write_file(name, "café".encode("latin-1"))
    elif size is not None:
        sparse(world.data_dir / name, size)
    decision = world.open(material=name)

    world.run()

    message = last(world.server)
    assert methods(world.server) == ["sendMessage"]
    assert f"Not sent:\n- {name} ({why})" in message.text
    world.server.tap(message, "Approve")
    world.run()
    assert world.decision(decision.id).answer == "approve"


def test_a_file_just_under_the_limit_is_sent(world: World) -> None:
    sparse(world.data_dir / "big.mp4", LIMIT - 1)
    world.open(material="big.mp4")

    world.run()

    assert methods(world.server) == ["sendVideo", "sendMessage"]
    assert len(world.server.sent[0].content) == LIMIT - 1


def test_a_folder_is_sent_within_the_limits(world: World, tmp_path: Path) -> None:
    for number in range(4):
        world.write_file(f"ep/b{number}.txt")
        world.write_file(f"ep/stills/c{number}.png")
        world.write_file(f"ep/out/v{number}.mp4")
    world.write_file("ep/z.png")
    world.write_file("ep/a.png")
    sparse(world.data_dir / "ep" / "a.mp4", LIMIT)
    world.write_file("ep/.hidden.png")
    world.write_file("ep/.cache/x.png")
    world.write_file("ep/node_modules/n.png")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes(b"secret")
    link_folder(world.data_dir / "ep" / "link", outside)
    world.open(material="ep")

    world.run()

    assert world.server.files("sendPhoto") == [
        "a.png",
        "z.png",
        "c0.png",
        "c1.png",
        "c2.png",
        "c3.png",
    ]
    # The too large a.mp4 does not take the video's place.
    assert world.server.files("sendVideo") == ["v0.mp4"]
    texts = [
        each.text.split("\n")[0]
        for each in world.server.sent[:-1]
        if each.method == "sendMessage"
    ]
    assert texts == ["ep/b0.txt", "ep/b1.txt"]
    message = last(world.server)
    assert "- ep/a.mp4 (50 MB or more)" in message.text
    assert "Not everything in ep was sent." in message.text
    assert b"secret" not in [each.content for each in world.server.sent]


def test_at_most_ten_unsent_paths_are_listed(world: World) -> None:
    for number in range(13):
        world.write_file(f"ep/{number:02}.bin")
    world.open(material="ep")

    world.run()

    text = last(world.server).text
    assert text.count("(unsupported)") == 10
    assert "- and 3 more" in text


def test_a_folder_is_looked_at_only_so_far(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("content_factory.telegram.material_files.ENTRY_LIMIT", 2)
    for number in range(4):
        world.write_file(f"ep/{number}.png")
    world.open(material="ep")

    world.run()

    assert len(world.server.files("sendPhoto")) == 2
    assert "Not everything in ep was sent." in last(world.server).text


def test_an_empty_folder_has_nothing_to_show(world: World) -> None:
    (world.data_dir / "ep").mkdir()
    world.open(material="ep")

    world.run()

    assert "- ep (nothing to show)" in last(world.server).text


@pytest.mark.parametrize("material", ["ep", "ep/inner/secret.png", "ep/inner"])
def test_material_that_became_a_link_outside_is_not_sent(
    material: str, world: World, tmp_path: Path
) -> None:
    world.write_file("ep/inner/secret.png", b"fine")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes(b"secret")
    world.open(material=material)
    linked = world.data_dir / ("ep" if material == "ep" else "ep/inner")
    shutil.rmtree(linked)
    link_folder(linked, outside)

    world.run()

    assert methods(world.server) == ["sendMessage"]
    assert f"- {material} (outside DATA_DIR)" in last(world.server).text


@pytest.mark.skipif(sys.platform == "win32", reason="needs symlink rights")
def test_a_file_link_in_a_folder_is_skipped(world: World, tmp_path: Path) -> None:
    (tmp_path / "secret.png").write_bytes(b"secret")
    (world.data_dir / "ep").mkdir()
    (world.data_dir / "ep" / "a.png").symlink_to(tmp_path / "secret.png")
    world.open(material="ep")

    world.run()

    assert methods(world.server) == ["sendMessage"]


@pytest.mark.parametrize("failure", [broken(), Failure(status=502)])
def test_an_upload_that_always_breaks_is_tried_three_times(
    failure: Failure, world: World
) -> None:
    world.write_file("a.mp4")
    world.open(material="a.mp4")
    world.open(subject="script")
    world.server.always["sendVideo"] = failure

    stop = world.run()

    assert world.server.requests.count("sendVideo") == 3
    assert stop.waits == [1, 2]
    first, second = world.server.with_buttons
    assert "- a.mp4 (upload failed)" in first.text
    assert "script" in second.text


def test_a_text_split_at_line_ends_names_its_path_on_every_message(
    world: World,
) -> None:
    text = "".join(f"line {number}\n" for number in range(800))
    world.write_file("a/notes.md", text.encode())
    world.open(material="a/notes.md")

    world.run()

    *pieces, _ = world.server.sent
    assert len(pieces) > 1
    heading = "a/notes.md\n\n"
    assert all(each.text.startswith(heading) for each in pieces)
    assert "".join(each.text.removeprefix(heading) for each in pieces) == text


def test_an_empty_text_file_still_shows_its_path(world: World) -> None:
    world.write_file("empty.md", b"")
    world.open(material="empty.md")

    world.run()

    assert world.server.sent[0].text.strip() == "empty.md"


def test_material_that_cannot_be_looked_at_is_named(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def denied(path: Path) -> bool:
        raise PermissionError

    world.write_file("a.png")
    world.open(material="a.png")
    bot = world.bot()
    monkeypatch.setattr(Path, "is_file", denied)

    world.run(bot)

    assert "- a.png (could not be read)" in last(world.server).text
