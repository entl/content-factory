"""The endpoints: each one reads the request, asks and answers."""

from dataclasses import dataclass

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from content_factory.analysis.asking import REQUESTED, AnalysisRequests
from content_factory.api.board import BoardReader
from content_factory.api.changes import ChangeFeed, server_sent_events
from content_factory.api.decisions import OwnerDecisions
from content_factory.api.design_jobs import DesignJobViews
from content_factory.api.designs import DesignViews
from content_factory.api.ideas import IdeaPosting
from content_factory.api.inputs import InvalidInput
from content_factory.api.library_changes import DesignChanges
from content_factory.api.material_library import MaterialLibrary, MaterialListing
from content_factory.api.media import MediaFile, MediaLibrary
from content_factory.api.publications import OwnerPublications
from content_factory.api.research import ResearchReader
from content_factory.api.trends import TrendViews
from content_factory.api.usage import UsageReader
from content_factory.api.usage_views import Usage
from content_factory.api.views import (
    Board,
    DesignJobView,
    DesignView,
    EpisodeDetail,
    InboxIdea,
    ResearchStatus,
    SerialDetail,
    TrendsView,
)
from content_factory.design_jobs.asking import DesignRequests, LibraryBuilds
from content_factory.design_library.images import MAX_PICTURE_BYTES
from content_factory.pipeline.vision_choices import VisionChoice
from content_factory.publish_confirmation import Draft
from content_factory.storage.records import AnswerResult, Decision, IdeaStatus


@dataclass(frozen=True)
class Endpoints:
    """What the endpoints ask."""

    board: BoardReader
    decisions: OwnerDecisions
    ideas: IdeaPosting
    usage: UsageReader
    media: MediaLibrary
    material: MaterialLibrary
    publications: OwnerPublications
    changes: ChangeFeed
    analyses: AnalysisRequests
    designs: DesignRequests
    design_jobs: DesignJobViews
    trends: TrendViews
    research: ResearchReader
    library: DesignViews
    library_changes: DesignChanges
    builds: LibraryBuilds


class NewIdeaBody(BaseModel):
    text: str


class ProposedDesignBody(BaseModel):
    name: str
    description: str
    look: str
    colours: str
    lettering: str
    motion: str
    links: list[str] = []


class DesignTextBody(BaseModel):
    name: str
    description: str


class AnswerBody(BaseModel):
    answer: str
    instructions: str | None = None
    design: str | None = None  # chosen when approving a vision


# A stored file is only data: opened by itself it may load and run nothing.
_DATA_HEADERS = {
    "Cache-Control": "no-cache",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}


@dataclass(frozen=True)
class ConfirmedPublication:
    publication_id: int


@dataclass(frozen=True)
class PostedIdea:
    slug: str
    status: IdeaStatus


@dataclass(frozen=True)
class RequestedAnalysis:
    detail: str


@dataclass(frozen=True)
class ChangedDesign:
    id: str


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

    @api.get("/decisions/{decision_id}/designs")
    def decision_designs(decision_id: int) -> VisionChoice | None:
        return endpoints.decisions.designs(_found(endpoints.decisions.get(decision_id)))

    @api.get("/inbox")
    def inbox() -> list[InboxIdea]:
        return endpoints.board.inbox()

    @api.get("/design-jobs")
    def design_jobs() -> list[DesignJobView]:
        return endpoints.design_jobs.every()

    @api.get("/trends")
    def trends() -> TrendsView:
        return endpoints.trends.trends()

    @api.get("/research")
    def research() -> ResearchStatus:
        return endpoints.research.status()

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

    @api.post("/inbox/{slug}/design", status_code=202)
    def create_design(slug: str, response: Response) -> DesignJobView:
        job, made = endpoints.designs.start(slug)
        if not made:
            response.status_code = 200
        return endpoints.design_jobs.of(job)

    @api.post("/trends/analysis", status_code=202)
    def analyse_trends() -> RequestedAnalysis:
        endpoints.analyses.request()
        return RequestedAnalysis(REQUESTED)

    @api.post("/decisions/{decision_id}/answer")
    def answer(decision_id: int, body: AnswerBody) -> AnswerResult:
        return _found(
            endpoints.decisions.answer(
                decision_id, body.answer, body.instructions, body.design
            )
        )


def _media(api: APIRouter, endpoints: Endpoints) -> None:
    @api.get("/serials/{slug}/episodes/{number}/media")
    def files(slug: str, number: int) -> list[MediaFile]:
        return _found(endpoints.media.files(slug, number))

    @api.get("/serials/{slug}/episodes/{number}/media/{path:path}")
    def file(slug: str, number: int, path: str) -> FileResponse:
        served = _found(endpoints.media.find(slug, number, path))
        return FileResponse(served.path, media_type=served.content_type)


def _material(api: APIRouter, endpoints: Endpoints) -> None:
    @api.get("/decisions/{decision_id}/material")
    def listing(decision_id: int) -> MaterialListing:
        return _found(endpoints.material.listing(decision_id))

    @api.get("/decisions/{decision_id}/material/{path:path}")
    def file(decision_id: int, path: str) -> FileResponse:
        served = _found(endpoints.material.find(decision_id, path))
        return FileResponse(
            served.path, media_type=served.content_type, headers=_DATA_HEADERS
        )


def _library(api: APIRouter, endpoints: Endpoints) -> None:
    @api.get("/designs")
    def designs() -> list[DesignView]:
        return endpoints.library.every()

    @api.get("/designs/{design_id}/pictures/{picture_id}")
    def picture(design_id: str, picture_id: str) -> FileResponse:
        served = _found(endpoints.library.picture(design_id, picture_id))
        return FileResponse(
            served.path, media_type=served.content_type, headers=_DATA_HEADERS
        )


async def _picture_of(request: Request) -> bytes:
    """The body, never read further than a picture may be long."""
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_PICTURE_BYTES:
            raise InvalidInput("the picture is too large")
    return bytes(content)


def _library_writes(api: APIRouter, endpoints: Endpoints) -> None:
    changes = endpoints.library_changes

    @api.post("/designs", status_code=201)
    def propose(body: ProposedDesignBody) -> ChangedDesign:
        brief = body.model_dump(include={"look", "colours", "lettering", "motion"})
        design_id = changes.propose(body.name, body.description, brief, body.links)
        return ChangedDesign(design_id)

    @api.post("/designs/{design_id}")
    def rename(design_id: str, body: DesignTextBody) -> ChangedDesign:
        changes.rename(design_id, body.name, body.description)
        return ChangedDesign(design_id)

    @api.post("/designs/{design_id}/pictures", status_code=201)
    async def add_picture(design_id: str, request: Request) -> ChangedDesign:
        content = await _picture_of(request)
        await run_in_threadpool(changes.add_picture, design_id, content)
        return ChangedDesign(design_id)

    @api.post("/designs/{design_id}/pictures/{picture_id}")
    async def replace_picture(
        design_id: str, picture_id: str, request: Request
    ) -> ChangedDesign:
        content = await _picture_of(request)
        await run_in_threadpool(changes.replace_picture, design_id, picture_id, content)
        return ChangedDesign(design_id)

    @api.post("/designs/{design_id}/archive")
    def archive(design_id: str) -> ChangedDesign:
        changes.archive(design_id)
        return ChangedDesign(design_id)

    @api.post("/designs/{design_id}/restore")
    def restore(design_id: str) -> ChangedDesign:
        changes.restore(design_id)
        return ChangedDesign(design_id)

    @api.post("/designs/{design_id}/build", status_code=202)
    def build(design_id: str, response: Response) -> DesignJobView:
        job, made = endpoints.builds.start(design_id)
        if not made:
            response.status_code = 200
        return endpoints.design_jobs.of(job)


def _publications(api: APIRouter, endpoints: Endpoints) -> None:
    @api.get("/publications/unconfirmed")
    def unconfirmed() -> list[Draft]:
        return endpoints.publications.list_unconfirmed()

    @api.post("/publications/{publication_id}/confirm")
    def confirm(publication_id: int) -> ConfirmedPublication:
        if not endpoints.publications.confirm(publication_id):
            raise HTTPException(404, "not found")
        return ConfirmedPublication(publication_id)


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
    for add in (
        _reads,
        _writes,
        _media,
        _material,
        _library,
        _library_writes,
        _publications,
        _events,
    ):
        add(api, endpoints)
    return api
