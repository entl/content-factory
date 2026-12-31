"""Wires the `render-design-stills` command."""

from functools import partial

from content_factory.design_library.library import DesignLibrary
from content_factory.design_library.picture_folder import DiskPictureFiles
from content_factory.design_library.sources import DemoStills, EpisodeStills
from content_factory.design_library.stills_maker import StillsMaker
from content_factory.errors import DesignStillsRunning
from content_factory.locking import Locked, file_lock
from content_factory.production.designs import DesignFolders
from content_factory.production.exclusive import ExclusiveRenderer
from content_factory.production.render_command import CommandRenderer, RenderMode
from content_factory.settings import DATA_DIR, DATABASE_URL, load_settings
from content_factory.storage.postgres import open_store

_LOCK = "design-stills.lock"


def render_design_stills() -> bool:
    """False when the stills of any design failed."""
    settings = load_settings(DATA_DIR, DATABASE_URL)
    data_dir = settings[DATA_DIR]
    open_database = partial(open_store, settings[DATABASE_URL])
    folders = DesignFolders(data_dir)
    renderer = ExclusiveRenderer(CommandRenderer(RenderMode.SILENT))
    maker = StillsMaker(
        DesignLibrary(open_database, folders, DiskPictureFiles(data_dir)),
        folders,
        (DemoStills(data_dir, renderer), EpisodeStills(data_dir, open_database)),
        partial(print, flush=True),
    )
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        with file_lock(data_dir / _LOCK):
            return maker.run()
    except Locked:
        raise DesignStillsRunning(
            "render-design-stills is already running for this DATA_DIR"
        ) from None
