"""Wires the analysis and the `analyse-trends` command."""

from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from content_factory.agent_run import run_role
from content_factory.analysis.asking import REQUESTED, AnalysisRequests
from content_factory.analysis.researcher import RoleResearcher
from content_factory.analysis.service import TrendAnalysis
from content_factory.collection.store import DiskCollectionStore
from content_factory.pipeline.ports import Clock
from content_factory.settings import (
    DATABASE_URL,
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
    settings = load_settings(TREND_ANALYSIS, TREND_ANALYSIS_MAX_TURNS)
    trends = TrendStore(data_dir)
    researcher = RoleResearcher(
        run_role,
        data_dir=data_dir,
        collections=DiskCollectionStore(data_dir),
        trends=trends,
        clock=clock,
        max_turns=settings[TREND_ANALYSIS_MAX_TURNS],
    )
    return TrendAnalysis(
        open_store=open_database,
        trends=trends,
        researcher=researcher,
        clock=clock,
        scheduled=settings[TREND_ANALYSIS],
        plan_wait=plan_wait,
    )


def request_analysis() -> None:
    settings = load_settings(DATABASE_URL, TREND_ANALYSIS, TREND_ANALYSIS_MAX_TURNS)
    AnalysisRequests(
        partial(open_store, settings[DATABASE_URL]),
        partial(datetime.now, UTC),
        settings[TREND_ANALYSIS],
    ).request()
    print(REQUESTED)
