"""Builds the web application from what it depends on."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.telemetry import TelemetryConfig
from starlette.types import ASGIApp

from content_factory.analysis.asking import AnalysisPending, AnalysisRequests
from content_factory.api.access import OwnerOnlyWrites, OwnOrigin
from content_factory.api.board import BoardReader
from content_factory.api.changes import ChangeFeed, Fingerprint
from content_factory.api.decisions import OwnerDecisions
from content_factory.api.design_jobs import DesignJobViews
from content_factory.api.designs import DesignViews
from content_factory.api.file_stamps import FileStamps
from content_factory.api.ideas import IdeaPosting
from content_factory.api.inputs import InvalidInput
from content_factory.api.library_changes import DesignChanges
from content_factory.api.material_library import MaterialLibrary
from content_factory.api.media import MediaLibrary
from content_factory.api.middleware import AccessControl, NoSniff
from content_factory.api.publications import OwnerPublications
from content_factory.api.renders import RenderFiles
from content_factory.api.research import ResearchReader
from content_factory.api.routes import Endpoints, api_router
from content_factory.api.site import WebSite
from content_factory.api.trends import TrendViews
from content_factory.api.usage import UsageReader
from content_factory.api.usage_files import UsageFiles
from content_factory.api.views import WorkerState
from content_factory.api.web_build import WebBuild
from content_factory.collection.status import CollectionStatus
from content_factory.decisions import DecisionService
from content_factory.design_jobs.asking import (
    DesignRequests,
    LibraryBuilds,
    NotStartable,
    UnknownIdea,
)
from content_factory.design_jobs.workshop import DiskWorkshop
from content_factory.design_library.editor import LibraryEditor
from content_factory.design_library.errors import (
    InvalidDesign,
    RefusedChange,
    UnknownDesign,
)
from content_factory.design_library.library import DesignLibrary
from content_factory.design_library.picture_folder import DiskPictureFiles
from content_factory.errors import StorageError
from content_factory.pipeline.idea_designs import IdeaDesigns
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.pipeline.ports import Clock, IdeaConflict
from content_factory.pipeline.vision_choices import VisionChoices
from content_factory.production.designs import DesignFolders
from content_factory.publish_confirmation import StorePublishConfirmation
from content_factory.settings import Secret
from content_factory.storage.repositories import OpenStore
from content_factory.trends.store import TrendStore

# Nothing about the requests or their failures leaves this PC.
_NO_TELEMETRY: TelemetryConfig = {
    "tracing": False,
    "metrics": False,
    "logs": False,
    "operation_spans": False,
    "auto_configure": False,
}

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Api:
    app: ASGIApp
    changes: ChangeFeed  # to be closed before the server waits for its requests


def build_app(
    *,
    open_store: OpenStore,
    data_dir: Path,
    intake: IdeaIntake,
    decisions: DecisionService,
    owner_secret: Secret | None,
    port: int,
    worker_state: Callable[[], WorkerState],
    clock: Clock,
    web: WebBuild,
    monthly_credits: int | None,
    scheduled_analysis: bool,
    collection: CollectionStatus,
) -> Api:
    usage_files = UsageFiles(data_dir)
    stamps = FileStamps(usage_files.records_file, usage_files.ledger_file)
    changes = ChangeFeed(
        Fingerprint(open_store, worker_state, stamps, collection.fingerprint)
    )
    design_jobs = DesignJobViews(open_store, clock)
    idea_files = IdeaFiles(data_dir)
    trends = TrendStore(data_dir)
    folders, pictures = DesignFolders(data_dir), DiskPictureFiles(data_dir)
    library = DesignLibrary(open_store, folders, pictures)
    workshop = DiskWorkshop(data_dir)
    editor = LibraryEditor(open_store, folders, pictures, workshop)
    idea_designs = IdeaDesigns(idea_files.read, library)
    owner_decisions = OwnerDecisions(
        open_store, decisions, VisionChoices(open_store, library, idea_designs)
    )
    endpoints = Endpoints(
        board=BoardReader(
            open_store,
            worker_state,
            idea_files.read,
            RenderFiles(data_dir).unfinished,
            design_jobs,
            trends.listing,
            idea_designs,
        ),
        decisions=owner_decisions,
        ideas=IdeaPosting(open_store, intake),
        usage=UsageReader(open_store, clock, usage_files, monthly_credits),
        media=MediaLibrary(open_store, data_dir),
        material=MaterialLibrary(owner_decisions.get, data_dir),
        publications=OwnerPublications(
            open_store, StorePublishConfirmation(open_store)
        ),
        changes=changes,
        analyses=AnalysisRequests(open_store, clock, scheduled_analysis),
        designs=DesignRequests(open_store, idea_files.read, workshop, clock),
        design_jobs=design_jobs,
        trends=TrendViews(open_store, trends.listing, idea_files.read),
        research=ResearchReader(
            open_store, clock, scheduled_analysis, worker_state, collection
        ),
        library=DesignViews(library, design_jobs),
        library_changes=DesignChanges(editor),
        builds=LibraryBuilds(open_store, library, clock),
    )
    # The interactive docs load scripts from a CDN.
    app = FastAPI(
        title="content-factory",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        telemetry=_NO_TELEMETRY,
    )
    app.include_router(api_router(endpoints))
    _answer_errors(app)
    site = WebSite(app, web)
    guarded = AccessControl(site, OwnOrigin(port), OwnerOnlyWrites(owner_secret))
    return Api(NoSniff(guarded), changes)


def _answer_errors(app: FastAPI) -> None:
    def fixed(status: int, detail: str) -> JSONResponse:
        return JSONResponse({"detail": detail}, status)

    @app.exception_handler(RequestValidationError)
    def malformed(request: Request, error: RequestValidationError) -> JSONResponse:
        # The default repeats what was sent, which may not even be encodable.
        return fixed(422, "the request is not of the expected form")

    @app.exception_handler(InvalidInput)
    def invalid(request: Request, error: InvalidInput) -> JSONResponse:
        return fixed(422, str(error))

    @app.exception_handler(IdeaConflict)
    def conflict(request: Request, error: IdeaConflict) -> JSONResponse:
        return fixed(409, str(error))

    @app.exception_handler(AnalysisPending)
    def pending(request: Request, error: AnalysisPending) -> JSONResponse:
        return fixed(409, str(error))

    @app.exception_handler(UnknownIdea)
    def unknown_idea(request: Request, error: UnknownIdea) -> JSONResponse:
        return fixed(404, "not found")

    @app.exception_handler(NotStartable)
    def not_startable(request: Request, error: NotStartable) -> JSONResponse:
        return fixed(409, str(error))

    @app.exception_handler(UnknownDesign)
    def unknown_design(request: Request, error: UnknownDesign) -> JSONResponse:
        return fixed(404, "not found")

    @app.exception_handler(RefusedChange)
    def refused_change(request: Request, error: RefusedChange) -> JSONResponse:
        return fixed(409, str(error))

    @app.exception_handler(InvalidDesign)
    def invalid_design(request: Request, error: InvalidDesign) -> JSONResponse:
        return fixed(422, str(error))

    @app.exception_handler(StorageError)
    def unavailable(request: Request, error: StorageError) -> JSONResponse:
        _log.error("a request failed: %s", type(error).__name__)
        return fixed(503, "the database cannot be used")
