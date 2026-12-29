"""The files a role's task is made from, read before any agent starts."""

from pathlib import Path

from content_factory.files import UnusableText, read_text
from content_factory.production.ports import StepFailed


def required_text(path: Path, data_dir: Path) -> str:
    """Raises `StepFailed` naming the file, never its content."""
    try:
        return read_text(path)
    except UnusableText as error:
        raise StepFailed(f"{path.relative_to(data_dir).as_posix()} {error}") from None
