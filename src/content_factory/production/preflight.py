"""Everything that can be checked for free before an agent starts."""

from content_factory import ffmpeg
from content_factory.production.designs import IncompleteDesign, read_design
from content_factory.production.episode import Design, EpisodePaths


class NotReady(Exception):
    """Something a run needs is missing. The message names all of it."""


def load_design(paths: EpisodePaths, design_id: str) -> Design:
    """The design, once it, the content policy and the video tools are there."""
    problems: list[str] = []
    design: Design | None = None
    try:
        design = read_design(paths.data_dir / "designs" / design_id)
    except IncompleteDesign as error:
        problems += error.problems
    if not paths.policy.is_file():
        problems.append(f"{paths.policy} is missing")
    try:
        ffmpeg.find_tools()
    except ffmpeg.ToolMissingError as error:
        problems.append(str(error))  # names ffmpeg or ffprobe
    if problems:
        raise NotReady("; ".join(problems))
    assert design is not None
    return design
