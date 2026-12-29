"""The pipeline's publisher on Postiz.

Every send is saved as an attempt before the request goes out, so that a crash
or a lost reply ends in a question to the owner and never in a second draft.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from content_factory.files import UnusableText, read_text
from content_factory.pipeline.ports import (
    MAX_CAPTION_LENGTH,
    Clock,
    DraftState,
    DraftStatus,
    UnknownDraft,
)
from content_factory.pipeline.progress import PLATFORM
from content_factory.postiz.client import (
    Channel,
    Media,
    PostizClient,
    PostizError,
    Refused,
)
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import StepFailed
from content_factory.storage.records import (
    DraftAttempt,
    DraftAttemptState,
    Episode,
    NewDraftAttempt,
)
from content_factory.storage.repositories import OpenStore, Store

DELIVERY_WAIT = timedelta(minutes=10)
POLL_SECONDS = 10
# A post is dated by Postiz's own clock, so the search is wider than the attempt.
_DATE_MARGIN = timedelta(days=1)


def _caption(paths: EpisodePaths) -> str:
    try:
        text = read_text(paths.post).strip()
    except UnusableText as problem:
        raise StepFailed(f"post.md {problem}") from None
    if len(text) > MAX_CAPTION_LENGTH:
        raise StepFailed(f"post.md is longer than {MAX_CAPTION_LENGTH} characters")
    return text


def _check_video(paths: EpisodePaths) -> None:
    if not paths.video.is_file() or paths.video.stat().st_size == 0:
        raise StepFailed("out/episode.mp4 is missing or empty")


def only_tiktok_channel(channels: list[Channel]) -> Channel:
    """The channel drafts go to. Raises `StepFailed` saying why there is none."""
    usable = [
        each for each in channels if each.platform == PLATFORM and not each.disabled
    ]
    if len(usable) != 1:
        raise StepFailed(
            f"Postiz must have one enabled TikTok channel, and has {len(usable)}"
        )
    if usable[0].needs_refresh:
        raise StepFailed("the TikTok channel in Postiz must be connected again")
    return usable[0]


def _episode(store: Store, paths: EpisodePaths) -> Episode:
    serial = store.serials.get_by_slug(paths.slug)
    assert serial is not None  # the pipeline publishes only its own episodes
    episode = store.episodes.get(serial.id, paths.number)
    assert episode is not None
    return episode


class PostizPublisher:
    def __init__(
        self,
        client: PostizClient,
        open_store: OpenStore,
        clock: Clock,
        sleep: Callable[[float], None],
    ) -> None:
        self._client = client
        self._open_store = open_store
        self._clock = clock
        self._sleep = sleep

    def find_draft(self, paths: EpisodePaths) -> DraftStatus:
        with self._open_store() as store:
            attempt = store.draft_attempts.latest(_episode(store, paths).id)
        if attempt is None or attempt.state == "refused":
            return DraftStatus(DraftState.NOT_SENT)
        if attempt.state == "sent":
            return DraftStatus(DraftState.SENT, attempt.postiz_post_id)
        if attempt.postiz_post_id is None:
            return DraftStatus(
                DraftState.UNKNOWN,
                reason="a send was interrupted or got no usable answer from Postiz",
            )
        try:
            self._confirm_delivery(
                attempt.id, attempt.postiz_post_id, attempt.started_at
            )
        except UnknownDraft as unknown:
            return DraftStatus(DraftState.UNKNOWN, reason=str(unknown))
        return DraftStatus(DraftState.SENT, attempt.postiz_post_id)

    def send_draft(self, paths: EpisodePaths) -> str:
        caption = _caption(paths)
        _check_video(paths)
        channel, media = self._upload(paths)
        attempt = self._start_attempt(paths)
        post_id = self._create_post(attempt, channel, media, caption)
        self._confirm_delivery(attempt.id, post_id, attempt.started_at)
        return post_id

    def _upload(self, paths: EpisodePaths) -> tuple[Channel, Media]:
        """Nothing here can create a draft, so every failure is an ordinary one."""
        try:
            channel = only_tiktok_channel(self._client.channels())
            return channel, self._client.upload_video(paths.video)
        except PostizError as error:
            raise StepFailed(str(error)) from None

    def _start_attempt(self, paths: EpisodePaths) -> DraftAttempt:
        with self._open_store() as store:
            episode = _episode(store, paths)
            # The pipeline publishes only approved ones; a second guard here.
            if episode.status != "approved":
                raise StepFailed(f"the episode is {episode.status}, not approved")
            return store.draft_attempts.start(
                NewDraftAttempt(episode_id=episode.id, started_at=self._clock())
            )

    def _create_post(
        self, attempt: DraftAttempt, channel: Channel, media: Media, caption: str
    ) -> str:
        try:
            post_id = self._client.create_inbox_draft(
                channel.id, media, caption, attempt.started_at
            )
        except Refused as refusal:
            self._settle(attempt.id, "refused")
            raise StepFailed(str(refusal)) from None
        except PostizError as error:
            self._settle(attempt.id, "unknown")
            raise UnknownDraft(str(error)) from None
        with self._open_store() as store:
            store.draft_attempts.record_post_id(attempt.id, post_id)
        return post_id

    def _confirm_delivery(
        self, attempt_id: int, post_id: str, started_at: datetime
    ) -> None:
        problem = self._delivery_problem(post_id, started_at)
        if problem is None:
            self._settle(attempt_id, "sent")
            return
        self._settle(attempt_id, "unknown")
        raise UnknownDraft(f"Postiz accepted the post but {problem}")

    def _delivery_problem(self, post_id: str, started_at: datetime) -> str | None:
        """Wait for Postiz to deliver the post; None once it has."""
        deadline = self._clock() + DELIVERY_WAIT
        while True:
            try:
                state = self._client.post_state(
                    post_id,
                    started_at - _DATE_MARGIN,
                    self._clock() + _DATE_MARGIN,
                )
            except PostizError:
                state = None  # asked again until the deadline
            if state == "PUBLISHED":  # for an upload: it reached the inbox
                return None
            if state == "ERROR":
                return "reported an error: look in TikTok and in Postiz"
            if state not in (None, "QUEUE"):
                return "reports it in an unexpected state"
            if self._clock() >= deadline:
                return "did not report it as delivered in time"
            self._sleep(POLL_SECONDS)

    def _settle(self, attempt_id: int, state: DraftAttemptState) -> None:
        with self._open_store() as store:
            store.draft_attempts.settle(attempt_id, state)
