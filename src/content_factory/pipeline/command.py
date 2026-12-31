"""Builds the real pipeline and wires the `pipeline-worker` command.

The only place that connects the pipeline to its roles and services.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from content_factory import freesound
from content_factory.agent_run import run_role
from content_factory.analysis.command import trend_analysis
from content_factory.decisions import DecisionService
from content_factory.design_jobs.command import design_line
from content_factory.design_library.library import OfferedDesigns
from content_factory.pipeline.animator import RoleAnimator
from content_factory.pipeline.bible import Bibles
from content_factory.pipeline.director import RoleDirector
from content_factory.pipeline.episode_sounds import EpisodeSounds
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.pipeline import PLAN_WAIT, Pipeline
from content_factory.pipeline.ports import (
    AgentFactory,
    Casting,
    Clock,
    Filming,
    Roles,
    Services,
)
from content_factory.pipeline.post_producer import RolePostProducer
from content_factory.pipeline.publishing_calendar import (
    LocalTime,
    PublishingCalendar,
    PublishingRules,
)
from content_factory.pipeline.safety_checker import RoleSafetyChecker
from content_factory.pipeline.script_writer import RoleScriptWriter
from content_factory.pipeline.sound_producer import RoleSoundProducer
from content_factory.pipeline.voice_list import SerialCasting
from content_factory.pipeline.voice_service import LedgerVoice
from content_factory.pipeline.worker import work
from content_factory.postiz.http_client import HttpPostizClient
from content_factory.postiz.publisher import PostizPublisher
from content_factory.production.claude_agent import ClaudeAgent
from content_factory.production.designs import DesignFolders
from content_factory.production.render_command import CommandRenderer, RenderMode
from content_factory.production.video_checker import ReportingVideoChecker
from content_factory.settings import (
    DATA_DIR,
    DATABASE_URL,
    DESIGN_MAX_ROUNDS,
    ELEVENLABS_API_KEY,
    ELEVENLABS_MONTHLY_CREDITS,
    MAX_UNPUBLISHED_DRAFTS,
    POSTIZ_API_KEY,
    POSTIZ_URL,
    PUBLISH_HOUR,
    SFX_MAX_CREDITS_PER_EPISODE,
    VOICE_MAX_CREDITS_PER_TAKE,
    SettingsError,
    load_settings,
)
from content_factory.sound_buying import buy_sounds
from content_factory.storage.postgres import open_saver, open_store
from content_factory.video_check import check_silent_video, check_video


def build_pipeline(*, clock: Clock, sleep: Callable[[float], None]) -> Pipeline:
    """The pipeline on the real roles and services, as the settings describe it.

    Raises `SettingsError`, also for a setting that only a purchase would read,
    so that no work starts without the credit limits.
    """
    settings = load_settings(
        DATA_DIR,
        DATABASE_URL,
        ELEVENLABS_API_KEY,
        ELEVENLABS_MONTHLY_CREDITS,
        VOICE_MAX_CREDITS_PER_TAKE,
        SFX_MAX_CREDITS_PER_EPISODE,
        POSTIZ_URL,
        POSTIZ_API_KEY,
        PUBLISH_HOUR,
        MAX_UNPUBLISHED_DRAFTS,
        DESIGN_MAX_ROUNDS,
    )
    data_dir = settings[DATA_DIR]
    open_database = partial(open_store, settings[DATABASE_URL])
    try:
        postiz = HttpPostizClient(settings[POSTIZ_URL], settings[POSTIZ_API_KEY])
    except ValueError as error:
        raise SettingsError(str(error)) from None
    agents: AgentFactory = partial(ClaudeAgent, run_role, data_dir=data_dir)
    casting = SerialCasting(data_dir)
    designs = DesignFolders(data_dir)
    bibles = Bibles(data_dir)
    roles = _roles(
        agents,
        casting,
        OfferedDesigns(designs, open_database),
        settings[VOICE_MAX_CREDITS_PER_TAKE],
        data_dir,
    )
    services = Services(
        voice=LedgerVoice(casting),
        casting=casting,
        sounds=EpisodeSounds(
            roles.sound_producer, data_dir, freesound.Freesound(), buy_sounds
        ),
        silent=Filming(
            CommandRenderer(RenderMode.SILENT),
            ReportingVideoChecker(check_silent_video),
        ),
        final=Filming(
            CommandRenderer(RenderMode.FINAL), ReportingVideoChecker(check_video)
        ),
        publisher=PostizPublisher(postiz, open_database, clock, sleep),
        designs=designs,
        bibles=bibles,
    )
    return Pipeline(
        data_dir=data_dir,
        open_store=open_database,
        open_saver=partial(open_saver, settings[DATABASE_URL]),
        decisions=DecisionService(open_database, data_dir, []),
        roles=roles,
        services=services,
        inbox=IdeaFiles(data_dir),
        clock=clock,
        between_steps=trend_analysis(data_dir, open_database, clock, PLAN_WAIT),
        last_in_line=design_line(
            data_dir, open_database, clock, PLAN_WAIT, settings[DESIGN_MAX_ROUNDS]
        ),
        calendar=PublishingCalendar(
            PublishingRules(settings[PUBLISH_HOUR], settings[MAX_UNPUBLISHED_DRAFTS]),
            LocalTime(),
        ),
    )


def _roles(
    agents: AgentFactory,
    casting: Casting,
    designs: OfferedDesigns,
    max_credits_per_take: int,
    data_dir: Path,
) -> Roles:
    return Roles(
        safety_checker=RoleSafetyChecker(agents, data_dir),
        director=RoleDirector(agents, designs),
        script_writer=RoleScriptWriter(agents, max_credits_per_take, casting),
        sound_producer=RoleSoundProducer(agents),
        animator=RoleAnimator(agents),
        post_producer=RolePostProducer(agents),
    )


def run_pipeline_worker() -> None:
    """Run the pipeline again and again, until the process is ended."""
    pipeline = build_pipeline(clock=partial(datetime.now, UTC), sleep=time.sleep)
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
    try:
        work(pipeline, threading.Event())
    except KeyboardInterrupt:
        pass
