"""The folder layout of DATA_DIR (docs/spec.md section 4)."""

import errno
from pathlib import Path

# Parents come before their children.
FOLDERS = (
    "policy",
    "memory",
    "memory/trends",
    "memory/trends/archive",
    "memory/ideas",
    "memory/suggestions",
    "memory/lessons",
    "memory/playbook",
    "designs",
    "design-jobs",
    "design-pictures",
    "sfx",
    "serials",
    "voice",
)


def create_layout(data_dir: Path) -> list[Path]:
    """Create the folders that are missing and return them."""
    created = []
    for folder in (data_dir, *(data_dir / name for name in FOLDERS)):
        if folder.is_dir():
            continue
        if folder.exists():
            raise NotADirectoryError(errno.ENOTDIR, "Not a folder", str(folder))
        folder.mkdir(parents=True)
        created.append(folder)
    return created
