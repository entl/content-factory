"""The file or folder a decision is about, as a path inside DATA_DIR."""

from pathlib import Path, PureWindowsPath

from content_factory.errors import MaterialError


def path_in_data_dir(material: str, data_dir: Path) -> str:
    """The resolved path relative to DATA_DIR, with forward slashes.

    The file does not have to exist. Backslashes separate folders on every
    system, so a path means the same wherever it was written.
    """
    text = material.replace("\\", "/")
    if not text.strip():
        raise MaterialError("material is empty")
    # Windows rules see every rooted, drive and UNC form, on Linux too.
    if PureWindowsPath(text).anchor:
        raise MaterialError("material must be a path relative to DATA_DIR")
    try:
        root = data_dir.resolve()
        resolved = (root / text).resolve()
    except (OSError, RuntimeError, ValueError):  # RuntimeError: a symlink loop
        raise MaterialError("material cannot be resolved") from None
    if resolved == root:
        raise MaterialError("material must not be DATA_DIR itself")
    if not resolved.is_relative_to(root):
        raise MaterialError("material leads outside DATA_DIR")
    return resolved.relative_to(root).as_posix()
