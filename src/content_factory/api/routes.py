"""The endpoints: each one reads the request, asks and answers."""

from dataclasses import dataclass

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from content_factory.api.board import BoardReader
from content_factory.api.changes import ChangeFeed, server_sent_events
from content_factory.api.decisions import OwnerDecisions
from content_factory.api.ideas import IdeaPosting
from content_factory.api.media import MediaFile, MediaLibrary
from content_factory.api.usage import UsageReader
from content_factory.api.usage_views import Usage
from content_factory.api.views import (
    Board,
    EpisodeDetail,
    InboxIdea,
    SerialDetail,
)
from content_factory.storage.records import AnswerResult, Decision, IdeaStatus


@dataclass(frozen=True)
class Endpoints:
    """What the endpoints ask."""

    board: BoardReader
    decisions: OwnerDecisions
    ideas: IdeaPosting
    usage: UsageReader
    media: MediaLibrary
    changes: ChangeFeed


class NewIdeaBody(BaseModel):
    text: str


class AnswerBody(BaseModel):
    answer: str
    instructions: str | None = None


@dataclass(frozen=True)
class PostedIdea:
    slug: str
    status: IdeaStatus


def _found[T](value: T | None) -> T:
    if value is None:
        raise HTTPException(404, "not found")
    return value


def _reads(api: APIRouter, endpoints: Endpoints) -> None:
    @api.get("/board")
    def board() -> Board:
        return endpoints.board.board()

    @api.get("/serials/{slug}")
    def serial(slug: str) -> SerialDetail:
        return _found(endpoints.board.serial(slug))

    @api.get("/serials/{slug}/episodes/{number}")
    def episode(slug: str, number: int) -> EpisodeDetail:
        return _found(endpoints.board.episode(slug, number))

    @api.get("/decisions")
    def open_decisions() -> list[Decision]:
        return endpoints.decisions.list_open()

    @api.get("/decisions/{decision_id}")
    def decision(decision_id: int) -> Decision:
        return _found(endpoints.decisions.get(decision_id))

    @api.get("/inbox")
    def inbox() -> list[InboxIdea]:
        return endpoints.board.inbox()

    @api.get("/usage")
    def usage() -> Usage:
        return endpoints.usage.this_month()


def _writes(api: APIRouter, endpoints: Endpoints) -> None:
    """Who may write is checked before the request gets here."""

    @api.post("/inbox", status_code=201)
    def add_idea(body: NewIdeaBody, response: Response) -> PostedIdea:
        submitted = endpoints.ideas.post(body.text)
        if not submitted.added:
            response.status_code = 200
        return PostedIdea(submitted.idea.slug, submitted.idea.status)

    @api.post("/decisions/{decision_id}/answer")
    def answer(decision_id: int, body: AnswerBody) -> AnswerResult:
        return _found(
            endpoints.decisions.answer(decision_id, body.answer, body.instructions)
        )


def _media(api: APIRouter, endpoints: Endpoints) -> None:
    @api.get("/serials/{slug}/episodes/{number}/media")
    def files(slug: str, number: int) -> list[MediaFile]:
        return _found(endpoints.media.files(slug, number))

    @api.get("/serials/{slug}/episodes/{number}/media/{path:path}")
    def file(slug: str, number: int, path: str) -> FileResponse:
        served = _found(endpoints.media.find(slug, number, path))
        return FileResponse(served.path, media_type=served.content_type)


def _events(api: APIRouter, endpoints: Endpoints) -> None:
    @api.get("/events")
    async def events() -> StreamingResponse:
        return StreamingResponse(
            server_sent_events(endpoints.changes),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store"},
        )


def api_router(endpoints: Endpoints) -> APIRouter:
    api = APIRouter(prefix="/api")
    for add in (_reads, _writes, _media, _events):
        add(api, endpoints)
    return api
