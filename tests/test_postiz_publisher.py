"""The Postiz publisher against a fake Postiz, alone and in the pipeline."""

import logging
import socket
import traceback
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fake_postiz import DROP, HANG, TIKTOK, FakePostiz, Reply, serving
from pipeline_fakes import START, Clock, Factory

from content_factory.pipeline.ports import DraftState, DraftStatus, UnknownDraft
from content_factory.postiz import http_client
from content_factory.postiz.client import Media, Refused
from content_factory.postiz.http_client import HttpPostizClient
from content_factory.postiz.publisher import PostizPublisher
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import StepFailed
from content_factory.publish_confirmation import StorePublishConfirmation
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.records import (
    EpisodeStatus,
    NewDraftAttempt,
    NewEpisode,
    NewSerial,
    Publication,
)

KEY = "KEY-recognisable-0123456789"
CAPTION = "A fox & a hen: what <next>?\n\n#fox #story"
VIDEO = bytes(range(256)) * 9000  # more than one chunk
ACCEPTED = Reply(200, [{"postId": "post-9", "integration": "channel-1"}])

REFUSED_REPLIES = {
    "bad request": Reply(400, {"msg": "no"}),
    "wrong key": Reply(401),
    "too many": Reply(429),
}
UNKNOWN_REPLIES: dict[str, Reply | str] = {
    "timeout": HANG,
    "broken connection": DROP,
    "redirect": Reply(302, location="/elsewhere"),
    "request timeout": Reply(408),
    "server error": Reply(500),
    "not JSON": Reply(200, b"<html>"),
    "no post": Reply(201, []),
    "two posts": Reply(201, [{"postId": "a"}, {"postId": "b"}]),
    "blank id": Reply(201, [{"postId": ""}]),
    "no id": Reply(201, [{}]),
    "an object": Reply(201, {"postId": "a"}),
}


@pytest.fixture
def postiz(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePostiz]:
    monkeypatch.setattr(http_client, "REQUEST_SECONDS", 1)
    with serving(monkeypatch) as server:
        yield server


def publisher_for(url: str, database: Any, clock: Clock) -> PostizPublisher:
    client = HttpPostizClient(url, Secret(KEY))
    return PostizPublisher(client, database, clock, clock.advance)


@dataclass
class Episode:
    """A made-up finished episode, approved, without the pipeline."""

    database: Secret
    data_dir: Path
    postiz: FakePostiz
    clock: Clock = field(default_factory=Clock)

    def __post_init__(self) -> None:
        self.paths = EpisodePaths(self.data_dir, "fox", "ep-01")
        self.paths.video.parent.mkdir(parents=True)
        self.paths.video.write_bytes(VIDEO)
        self.paths.post.write_bytes(f"\n{CAPTION}\n\n".encode())
        with open_store(self.database) as store:
            serial = store.serials.add(NewSerial(slug="fox", status="production"))
            episode = store.episodes.add(
                NewEpisode(serial_id=serial.id, number=1, status="approved")
            )
        self.id = episode.id

    def publisher(self) -> PostizPublisher:
        return publisher_for(self.postiz.url, self.store, self.clock)

    def store(self) -> Any:
        return open_store(self.database)

    def latest(self) -> tuple[str, str | None] | None:
        with self.store() as store:
            attempt = store.draft_attempts.latest(self.id)
        return None if attempt is None else (attempt.state, attempt.postiz_post_id)


@pytest.fixture
def episode(database: Secret, tmp_path: Path, postiz: FakePostiz) -> Episode:
    return Episode(database, tmp_path / "data", postiz)


def test_a_send_uploads_the_video_and_asks_for_an_inbox_draft(
    episode: Episode, postiz: FakePostiz
) -> None:
    assert episode.publisher().send_draft(episode.paths) == "post-1"

    assert [f"{each.method} {each.path}" for each in postiz.requests] == [
        "GET /integrations",
        "POST /upload",
        "POST /posts",
        "GET /posts",
    ]
    assert {each.headers["Authorization"] for each in postiz.requests} == {KEY}
    assert postiz.video() == VIDEO
    (body,) = postiz.post_bodies()
    assert body == {
        "type": "now",
        "date": "2030-01-01T00:00:00+00:00",
        "shortLink": False,
        "tags": [],
        "posts": [
            {
                "integration": {"id": "channel-1"},
                "value": [
                    {
                        "content": CAPTION,
                        "image": [
                            {
                                "id": "media-1",
                                "path": f"{postiz.url}/uploads/file.mp4",
                            }
                        ],
                    }
                ],
                "settings": {
                    "__type": "tiktok",
                    "content_posting_method": "UPLOAD",
                    "privacy_level": "SELF_ONLY",
                    "duet": False,
                    "stitch": False,
                    "comment": False,
                    "autoAddMusic": "no",
                    "brand_content_toggle": False,
                    "brand_organic_toggle": False,
                },
            }
        ],
    }
    assert episode.latest() == ("sent", "post-1")


BAD_INPUTS: dict[str, tuple[str, Any]] = {
    "no video": ("episode.mp4 is missing", lambda e: e.paths.video.unlink()),
    "empty video": ("episode.mp4 is missing", lambda e: e.paths.video.write_bytes(b"")),
    "no post": ("post.md is missing", lambda e: e.paths.post.unlink()),
    "blank post": ("post.md is blank", lambda e: e.paths.post.write_text(" \n")),
    "long post": (
        "longer than 2000",
        lambda e: e.paths.post.write_text("x" * 2001),
    ),
    "no channel": ("has 0", lambda e: e.postiz.channels.clear()),
    "another platform": (
        "has 0",
        lambda e: e.postiz.channels[0].update(identifier="youtube"),
    ),
    "disabled channel": (
        "has 0",
        lambda e: e.postiz.channels[0].update(disabled=True),
    ),
    "two channels": (
        "has 2",
        lambda e: e.postiz.channels.append({**TIKTOK, "id": "channel-2"}),
    ),
    "refresh needed": (
        "connected again",
        lambda e: e.postiz.channels[0].update(refreshNeeded=True),
    ),
    "failed lookup": (
        "GET /integrations: HTTP 500",
        lambda e: e.postiz.replies.update({"GET /integrations": [Reply(500)]}),
    ),
    "failed upload": (
        "POST /upload: HTTP 500",
        lambda e: e.postiz.replies.update({"POST /upload": [Reply(500)]}),
    ),
}


@pytest.mark.parametrize(("problem", "spoil"), BAD_INPUTS.values(), ids=BAD_INPUTS)
def test_a_bad_input_fails_before_any_post(
    episode: Episode, postiz: FakePostiz, problem: str, spoil: Any
) -> None:
    spoil(episode)

    with pytest.raises(StepFailed, match=problem):
        episode.publisher().send_draft(episode.paths)

    assert postiz.received("POST /posts") == []
    assert episode.latest() is None


def test_a_post_of_2000_characters_is_sent(episode: Episode) -> None:
    episode.paths.post.write_text("x" * 2000 + "\n")

    episode.publisher().send_draft(episode.paths)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://localhost",
        "localhost:4007",
        "http://postiz.example.com",
        "http://10.0.0.1:4007",
        "https://user:word@postiz.example.com",
        "https://postiz.example.com/api",
        "https://postiz.example.com?a=1",
        "https://postiz.example.com#a",
        "http://localhost:port",
        "https://",
        "https://postiz example.com",
    ],
)
def test_an_unsafe_address_is_refused(url: str) -> None:
    with pytest.raises(ValueError, match="POSTIZ_URL") as error:
        HttpPostizClient(url, Secret(KEY))
    assert "word" not in str(error.value).replace("password", "")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:4007",
        "http://127.0.0.1:4007/",
        "http://[::1]:4007",
        "https://postiz.example.com",
    ],
)
def test_a_safe_address_is_accepted(url: str) -> None:
    HttpPostizClient(url, Secret(KEY))


@pytest.mark.parametrize(
    ("url", "address"),
    [
        ("http://localhost", ("localhost", 80)),
        ("http://[::1]", ("::1", 80)),
        ("https://[::1]", ("::1", 443)),
        ("https://[2001:db8::1]", ("2001:db8::1", 443)),
        ("http://[::1]:4007", ("::1", 4007)),
    ],
)
def test_the_client_connects_to_the_address_host_and_port(
    monkeypatch: pytest.MonkeyPatch, url: str, address: tuple[str, int]
) -> None:
    looked_up = []

    def lookup(host: str, port: int, *args: object) -> None:
        looked_up.append((host, port))
        raise OSError("no network in tests")

    monkeypatch.setattr(socket, "getaddrinfo", lookup)

    with pytest.raises(Refused):
        HttpPostizClient(url, Secret(KEY)).channels()

    assert looked_up == [address]


def test_a_key_that_no_header_can_hold_is_refused_without_showing_it() -> None:
    with pytest.raises(ValueError, match="POSTIZ_API_KEY") as error:
        HttpPostizClient("http://localhost", Secret(f"{KEY}\nmore"))
    assert KEY not in str(error.value)


@pytest.mark.parametrize("reply", REFUSED_REPLIES.values(), ids=REFUSED_REPLIES)
def test_a_refused_post_is_an_ordinary_failure(
    episode: Episode, postiz: FakePostiz, reply: Reply
) -> None:
    postiz.replies["POST /posts"] = [reply]

    with pytest.raises(StepFailed, match=f"POST /posts: HTTP {reply.status}"):
        episode.publisher().send_draft(episode.paths)

    assert episode.latest() == ("refused", None)


def test_a_post_that_cannot_connect_is_refused(
    episode: Episode, postiz: FakePostiz
) -> None:
    postiz.stop_after_upload = True

    with pytest.raises(StepFailed, match="POST /posts"):
        episode.publisher().send_draft(episode.paths)

    assert episode.latest() == ("refused", None)


@pytest.mark.parametrize("reply", UNKNOWN_REPLIES.values(), ids=UNKNOWN_REPLIES)
def test_an_unclear_post_is_unknown(
    episode: Episode, postiz: FakePostiz, reply: Reply | str
) -> None:
    postiz.replies["POST /posts"] = [reply]

    with pytest.raises(UnknownDraft, match="POST /posts"):
        episode.publisher().send_draft(episode.paths)

    assert episode.latest() == ("unknown", None)
    assert episode.publisher().find_draft(episode.paths).state is DraftState.UNKNOWN
    assert len(postiz.received("POST /posts")) == 1


@pytest.mark.parametrize("status", [200, 201])
def test_one_post_id_is_accepted(
    episode: Episode, postiz: FakePostiz, status: int
) -> None:
    postiz.replies["POST /posts"] = [Reply(status, ACCEPTED.body)]
    postiz.replies["GET /posts"] = [
        Reply(200, {"posts": [{"id": "post-9", "state": "PUBLISHED"}]})
    ]

    assert episode.publisher().send_draft(episode.paths) == "post-9"
    assert episode.latest() == ("sent", "post-9")


def test_delivery_is_waited_for(episode: Episode, postiz: FakePostiz) -> None:
    postiz.states = ["QUEUE", "QUEUE", "PUBLISHED"]
    # A status request that fails, and one that lacks the post, are tried again.
    postiz.replies["GET /posts"] = [Reply(500), Reply(200, {"posts": []})]

    episode.publisher().send_draft(episode.paths)

    assert len(postiz.received("GET /posts")) == 5
    assert episode.clock() == START + timedelta(seconds=40)


@pytest.mark.parametrize(
    ("state", "problem", "waited"),
    [
        ("ERROR", "reported an error", 0),
        ("DRAFT", "unexpected state", 0),
        ("QUEUE", "did not report it as delivered", 600),
    ],
)
def test_a_post_that_is_not_delivered_is_unknown(
    episode: Episode, postiz: FakePostiz, state: str, problem: str, waited: int
) -> None:
    postiz.states = [state]

    with pytest.raises(UnknownDraft, match=problem):
        episode.publisher().send_draft(episode.paths)

    assert episode.latest() == ("unknown", "post-1")
    assert episode.clock() == START + timedelta(seconds=waited)


@pytest.mark.parametrize(
    ("state", "post_id", "answer", "asked"),
    [
        (None, None, DraftState.NOT_SENT, 0),
        ("refused", None, DraftState.NOT_SENT, 0),
        ("sent", "post-1", DraftState.SENT, 0),
        ("started", None, DraftState.UNKNOWN, 0),
        ("unknown", None, DraftState.UNKNOWN, 0),
        ("started", "post-1", DraftState.SENT, 1),
        ("unknown", "post-1", DraftState.SENT, 1),
    ],
)
def test_find_draft_answers_from_the_latest_attempt(
    episode: Episode,
    postiz: FakePostiz,
    state: Any,
    post_id: str | None,
    answer: DraftState,
    asked: int,
) -> None:
    postiz.replies["GET /posts"] = [
        Reply(200, {"posts": [{"id": "post-1", "state": "PUBLISHED"}]})
    ]
    if state is not None:
        with episode.store() as store:
            attempt = store.draft_attempts.start(
                NewDraftAttempt(episode_id=episode.id, started_at=START)
            )
            if post_id is not None:
                store.draft_attempts.record_post_id(attempt.id, post_id)
            store.draft_attempts.settle(attempt.id, state)

    found = episode.publisher().find_draft(episode.paths)

    assert found.state is answer
    assert found.post_id == (post_id if answer is DraftState.SENT else None)
    assert len(postiz.requests) == asked


def test_an_accepted_post_is_never_found_as_not_sent(
    episode: Episode, postiz: FakePostiz
) -> None:
    with episode.store() as store:
        attempt = store.draft_attempts.start(
            NewDraftAttempt(episode_id=episode.id, started_at=START)
        )
        store.draft_attempts.record_post_id(attempt.id, "post-1")
    postiz.replies["GET /posts"] = [Reply(200, {"posts": []})] * 100

    found = episode.publisher().find_draft(episode.paths)

    assert found == DraftStatus(
        DraftState.UNKNOWN,
        reason="Postiz accepted the post but did not report it as delivered in time",
    )


def test_a_redirect_is_not_followed(
    episode: Episode, postiz: FakePostiz, monkeypatch: pytest.MonkeyPatch
) -> None:
    with serving(monkeypatch) as elsewhere:
        target = f"{elsewhere.url}/api/public/v1/integrations"
        postiz.replies["GET /integrations"] = [Reply(307, location=target)]

        with pytest.raises(StepFailed, match="HTTP 307"):
            episode.publisher().send_draft(episode.paths)

        assert elsewhere.requests == []


def test_the_client_errors_name_no_reply_body(postiz: FakePostiz) -> None:
    postiz.replies["POST /posts"] = [Reply(400, {"msg": "private words"})]
    client = HttpPostizClient(postiz.url, Secret(KEY))

    with pytest.raises(Exception, match="HTTP 400") as error:
        client.create_inbox_draft("channel-1", Media("m", "p.mp4"), "text", START)

    assert "private" not in "".join(traceback.format_exception(error.value))


@pytest.mark.parametrize("status", ["production", "draft_sent", "dropped"])
def test_only_an_approved_episode_is_posted(
    episode: Episode, postiz: FakePostiz, status: EpisodeStatus
) -> None:
    with episode.store() as store:
        store.episodes.change_status(episode.id, status)

    with pytest.raises(StepFailed, match="not approved"):
        episode.publisher().send_draft(episode.paths)

    assert postiz.received("POST /posts") == []
    assert episode.latest() is None


# In the pipeline


class Line:
    """The pipeline with the real publisher; the other roles are fakes."""

    def __init__(self, database: Secret, folder: Path, postiz: FakePostiz) -> None:
        self.factory = Factory(database, folder)
        self.factory.world.hook = self._finish_the_episode
        self.postiz = postiz
        self.publisher = publisher_for(
            postiz.url, self.factory.open_store, self.factory.clock
        )

    def _finish_the_episode(self, event: str, episode: str) -> None:
        if event == "end:post":
            paths = EpisodePaths(self.factory.data_dir, "fox", episode)
            paths.post.write_bytes(CAPTION.encode())

    def services(self) -> Any:
        return self.factory.pipeline_services(publisher=self.publisher)

    def run_once(self) -> datetime | None:
        return self.factory.run_once(services=self.services())

    def start(self, hour: int = 18) -> None:
        """Approve the vision, at that hour of the first day."""
        self.factory.clock.advance(hour * 3600)
        self.factory.submit()
        self.run_once()
        self.factory.answer()

    def publications(self) -> list[Publication]:
        with self.factory.open_store() as store:
            return store.publications.list_all()


@pytest.fixture
def line(database: Secret, tmp_path: Path, postiz: FakePostiz) -> Line:
    return Line(database, tmp_path, postiz)


def test_a_sent_draft_is_recorded_and_can_be_confirmed(line: Line) -> None:
    line.start()
    line.run_once()

    (publication,) = line.publications()
    assert publication.postiz_post_id == "post-1"
    assert publication.draft_sent_at == line.factory.clock()
    assert line.factory.statuses()[2][0] == "draft_sent"
    StorePublishConfirmation(line.factory.open_store).confirm(publication.id)
    assert line.factory.statuses()[2][0] == "published"


# Which replies are unknown is the publisher's to say, above; the pipeline treats
# them all the same way.
@pytest.mark.parametrize("reply", ["timeout", "server error"])
def test_an_unknown_post_is_never_repeated_without_an_answer(
    line: Line, postiz: FakePostiz, reply: str
) -> None:
    postiz.replies["POST /posts"] = [UNKNOWN_REPLIES[reply]]
    line.start()
    line.run_once()
    line.factory.clock.advance(3 * 24 * 3600)
    line.run_once()

    (question,) = line.factory.open_decisions()
    assert "unknown whether the draft was sent: Postiz: POST /posts" in question.reason
    assert len(postiz.received("POST /posts")) == 1


@pytest.mark.parametrize(
    ("states", "problem"),
    [(["ERROR"], "reported an error"), (["QUEUE"], "as delivered in time")],
)
def test_an_undelivered_post_asks_the_owner_with_the_reason(
    line: Line, postiz: FakePostiz, states: list[str], problem: str
) -> None:
    postiz.states = states
    line.start()
    line.run_once()

    (question,) = line.factory.open_decisions()
    assert problem in question.reason
    assert line.publications() == []


def test_send_again_waits_for_the_next_slot_and_sends_once(
    line: Line, postiz: FakePostiz
) -> None:
    postiz.replies["POST /posts"] = [DROP]
    line.start()
    line.run_once()
    line.factory.answer("request_changes", "send it again")

    assert line.run_once() == START + timedelta(days=1, hours=18)
    assert len(postiz.received("POST /posts")) == 1
    line.factory.clock.now = START + timedelta(days=1, hours=18)
    line.run_once()

    assert len(postiz.received("POST /posts")) == 2
    assert line.factory.statuses()[2][0] == "draft_sent"


class Stopped(BaseException):
    """The process ends here: nothing after it runs."""


def stopping(method: Any, *, after: bool) -> Any:
    def call(*args: Any) -> Any:
        if after:
            method(*args)
        raise Stopped

    return call


@pytest.mark.parametrize(
    ("request_name", "after", "posts", "ends_sent"),
    [
        ("create_inbox_draft", False, 0, False),  # the attempt is saved
        ("create_inbox_draft", True, 1, False),  # Postiz has it, the reply is lost
        ("post_state", False, 1, True),  # the post id is saved
    ],
)
def test_a_stop_during_a_send_sends_no_second_post(
    line: Line,
    postiz: FakePostiz,
    monkeypatch: pytest.MonkeyPatch,
    request_name: str,
    after: bool,
    posts: int,
    ends_sent: bool,
) -> None:
    line.start()
    method = getattr(HttpPostizClient, request_name)
    with monkeypatch.context() as patched:
        patched.setattr(HttpPostizClient, request_name, stopping(method, after=after))
        with pytest.raises(Stopped):
            line.run_once()

    # The same day, although the attempt has used it up.
    line.run_once()

    assert len(postiz.received("POST /posts")) == posts
    if ends_sent:
        (publication,) = line.publications()
        assert publication.draft_sent_at == START + timedelta(hours=18)
        assert line.factory.open_decisions() == []
    else:
        (question,) = line.factory.open_decisions()
        assert "was interrupted" in question.reason


def test_the_key_is_saved_nowhere(
    line: Line,
    postiz: FakePostiz,
    tmp_path: Path,
    database: Secret,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    postiz.replies["POST /posts"] = [Reply(403, {"msg": KEY}), Reply(500, KEY.encode())]
    line.start()
    for _ in range(2):  # refused, then unknown
        line.run_once()
        line.factory.answer()  # run the step again, then treat as sent
    line.run_once()
    line.factory.clock.now = datetime(2030, 1, 3, 18, tzinfo=UTC)
    line.run_once()  # the second episode succeeds

    assert len(line.publications()) == 2
    saved = [path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()]
    assert not any(KEY.encode() in content for content in saved)
    with psycopg.connect(database.get_secret_value()) as connection:
        tables = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
        for (table,) in tables:
            query = psycopg.sql.SQL("SELECT t::text FROM {} AS t")
            rows = connection.execute(query.format(psycopg.sql.Identifier(table)))
            text = "".join(row[0] for row in rows)
            assert KEY not in text
            assert KEY.encode().hex() not in text  # the saver's binary columns
    output = capsys.readouterr()
    assert KEY not in output.out + output.err + caplog.text
