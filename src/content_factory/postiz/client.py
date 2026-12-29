"""What the publisher needs from Postiz.

Errors name the request and the HTTP status or the kind of failure, never the
key or anything Postiz answered.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol


class PostizError(Exception):
    """A request that did not succeed."""

    def __init__(self, request: str, problem: str) -> None:
        super().__init__(f"Postiz: {request}: {problem}")


class Refused(PostizError):
    """Postiz certainly did not act on it."""


class Unclear(PostizError):
    """Postiz may or may not have acted on it."""


@dataclass(frozen=True)
class Channel:
    """A connected account, which Postiz calls an integration."""

    id: str
    platform: str
    disabled: bool
    needs_refresh: bool


@dataclass(frozen=True)
class Media:
    """An uploaded file."""

    id: str
    path: str


class PostizClient(Protocol):
    def channels(self) -> list[Channel]: ...

    def upload_video(self, video: Path) -> Media: ...

    def create_inbox_draft(
        self, channel_id: str, media: Media, caption: str, at: datetime
    ) -> str:
        """Ask for the video in TikTok's inbox and return the post's id.

        It is never a public post. Raises `Refused` or `Unclear`.
        """
        ...

    def post_state(self, post_id: str, since: datetime, until: datetime) -> str | None:
        """The post's state among those dated in the range, or None when absent."""
        ...
