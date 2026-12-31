"""Wires the analysis and the `analyse-trends` command."""

from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from content_factory.agent_run import run_role
from content_factory.analysis.asking import REQUESTED, AnalysisRequests
from content_factory.analysis.design_store import StoredDesigns
from content_factory.analysis.idea_keeper import IdeaKeeper
from content_factory.analysis.idea_store import StoredIdeas
from content_factory.analysis.researcher import RoleResearcher
from content_factory.analysis.service import TrendAnalysis
from content_factory.analysis.thumbnails import HOST, Thumbnails
from content_factory.collection.fetch import HttpsHost
from content_factory.collection.store import DiskCollectionStore
from content_factory.design_jobs.workshop import DiskWorkshop
from content_factory.design_library.editor import LibraryEditor
from content_factory.design_library.library import DesignLibrary
from content_factory.design_library.picture_folder import DiskPictureFiles
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.pipeline.ports import Clock
from content_factory.production.designs import DesignFolders
from content_factory.settings import (
    DATABASE_URL,
    MAX_PROPOSED_DESIGNS,
    MAX_WAITING_RESEARCHER_IDEAS,
    TREND_ANALYSIS,
    TREND_ANALYSIS_MAX_TURNS,
    load_settings,
)
from content_factory.storage.postgres import open_store
from content_factory.storage.repositories import OpenStore
from content_factory.trends.store import TrendStore


def trend_analysis(
    data_dir: Path, open_database: OpenStore, clock: Clock, plan_wait: timedelta
) -> TrendAnalysis:
    """The analysis on the real researcher, as the settings describe it."""
    settings = load_settings(
        TREND_ANALYSIS,
        TREND_ANALYSIS_MAX_TURNS,
        MAX_WAITING_RESEARCHER_IDEAS,
        MAX_PROPOSED_DESIGNS,
    )
    thumbnails = Thumbnails(HttpsHost(HOST))
    trends = TrendStore(data_dir)
    researcher = RoleResearcher(
        run_role,
        data_dir=data_dir,
        collections=DiskCollectionStore(data_dir),
        trends=trends,
        clock=clock,
        max_turns=settings[TREND_ANALYSIS_MAX_TURNS],
        thumbnails=thumbnails,
    )
    return TrendAnalysis(
        open_store=open_database,
        trends=trends,
        researcher=researcher,
        ideas=idea_keeper(
            data_dir,
            open_database,
            settings[MAX_WAITING_RESEARCHER_IDEAS],
            settings[MAX_PROPOSED_DESIGNS],
            thumbnails,
        ),
        clock=clock,
        scheduled=settings[TREND_ANALYSIS],
        plan_wait=plan_wait,
    )


def idea_keeper(
    data_dir: Path,
    open_database: OpenStore,
    max_waiting: int,
    max_proposed: int,
    thumbnails: Thumbnails,
) -> IdeaKeeper:
    files = IdeaFiles(data_dir)
    memory = StoredIdeas(open_database, files, IdeaIntake(open_database, files))
    folders, pictures = DesignFolders(data_dir), DiskPictureFiles(data_dir)
    designs = StoredDesigns(
        open_database,
        DesignLibrary(open_database, folders, pictures),
        LibraryEditor(open_database, folders, pictures, DiskWorkshop(data_dir)),
        thumbnails,
    )
    return IdeaKeeper(memory, designs, max_waiting, max_proposed)


def request_analysis() -> None:
    settings = load_settings(DATABASE_URL, TREND_ANALYSIS, TREND_ANALYSIS_MAX_TURNS)
    AnalysisRequests(
        partial(open_store, settings[DATABASE_URL]),
        partial(datetime.now, UTC),
        settings[TREND_ANALYSIS],
    ).request()
    print(REQUESTED)
