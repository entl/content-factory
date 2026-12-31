"""Wires the design jobs on the real roles, renderer and folders."""

from datetime import timedelta
from pathlib import Path

from content_factory.agent_run import run_role
from content_factory.design_jobs.service import DesignLine
from content_factory.design_jobs.studio import RenderedDemo
from content_factory.design_jobs.team import RoleDesignTeam
from content_factory.design_jobs.workshop import DiskWorkshop
from content_factory.design_library.library import DesignLibrary
from content_factory.design_library.picture_folder import DiskPictureFiles
from content_factory.pipeline.ports import Clock
from content_factory.production.designs import DesignFolders
from content_factory.production.exclusive import ExclusiveRenderer
from content_factory.production.render_command import CommandRenderer, RenderMode
from content_factory.storage.repositories import OpenStore


def design_line(
    data_dir: Path,
    open_database: OpenStore,
    clock: Clock,
    plan_wait: timedelta,
    max_rounds: int,
) -> DesignLine:
    workshop = DiskWorkshop(data_dir)
    renderer = ExclusiveRenderer(CommandRenderer(RenderMode.SILENT))
    return DesignLine(
        open_store=open_database,
        team=RoleDesignTeam(run_role, data_dir),
        studio=RenderedDemo(data_dir, workshop, renderer),
        workshop=workshop,
        shelf=DesignLibrary(
            open_database, DesignFolders(data_dir), DiskPictureFiles(data_dir)
        ),
        clock=clock,
        max_rounds=max_rounds,
        plan_wait=plan_wait,
    )
