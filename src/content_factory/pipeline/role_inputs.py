"""What a role is given: the files its task is made from, and its limits."""

from pathlib import Path

from content_factory.files import UnusableText, read_text
from content_factory.pipeline.ports import EpisodeBrief
from content_factory.production.ports import StepFailed
from content_factory.production.roles import Role
from content_factory.storage.records import IdeaOrigin


def script_references(brief: EpisodeBrief) -> list[str]:
    """The lines of a task that name what a script has to agree with."""
    paths = brief.paths
    return [
        f"Vision: {paths.vision}",
        f"Bible: {paths.bible}",
        f"Design instructions: {brief.design.instructions}",
        f"Content policy: {paths.policy}",
        f"Playbook folder: {paths.playbook}",
        f"Accepted lessons folder: {paths.lessons}",
        "The playbook and lessons folders may be empty or missing.",
    ]


def required_text(path: Path, data_dir: Path) -> str:
    """Raises `StepFailed` naming the file, never its content."""
    try:
        return read_text(path)
    except UnusableText as error:
        raise StepFailed(f"{path.relative_to(data_dir).as_posix()} {error}") from None


def role_for_idea(role: Role, origin: IdeaOrigin) -> Role:
    """The role as it may judge or expand an idea before the owner approves.

    Decided by the saved origin, never by the idea's text. Only the owner's idea
    leaves the role as it is.
    """
    return role if origin == "owner" else role.confined_to_folder()
