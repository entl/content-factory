"""How far a render is, as its `render-progress.json` says."""

import json
from datetime import datetime
from pathlib import Path

from content_factory.api.views import RenderView
from content_factory.errors import MaterialError
from content_factory.material import path_in_data_dir
from content_factory.production.episode import EpisodePaths


class RenderFiles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def unfinished(self, slug: str, number: int) -> RenderView | None:
        """None when no render waits or runs, or the file cannot be used."""
        paths = EpisodePaths(Path(), slug, f"ep-{number:02d}")
        try:
            within = path_in_data_dir(paths.render_progress.as_posix(), self._data_dir)
            found = json.loads((self._data_dir / within).read_bytes())
            if found["state"] not in ("waiting", "running"):
                return None
            return RenderView(
                render=str(found["render"]),
                state=found["state"],
                started_at=datetime.fromisoformat(found["started_at"]),
                updated_at=datetime.fromisoformat(found["updated_at"]),
                seconds=float(found["seconds"]),
            )
        # Writing it is best effort, so a missing or odd file is nothing to report.
        except (MaterialError, OSError, ValueError, KeyError, TypeError):
            return None
