"""Copy a design and the sound library from ai-videos into DATA_DIR.

Nothing is written under the source folder, and nothing is deleted from DATA_DIR
except this module's own temporary files. Everything that can refuse an import is
checked before the first write.

`designs/<id>/.import.json` and `sfx/.import.json` record what was written, so a
later import can tell the owner's edits from untouched copies.
"""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from content_factory.settings import is_within

# Folders with these names hold installed or generated files.
SKIPPED_FOLDERS = frozenset(
    {"node_modules", ".git", "out", "dist", "build", ".cache", "__pycache__"}
)
# Installing dependencies can rewrite these, so their edits do not count.
LOCKFILES = frozenset(
    {
        "package-lock.json",
        "npm-shrinkwrap.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "bun.lock",
        "bun.lockb",
    }
)
RECORD = ".import.json"


class ImportRefused(Exception):
    """The import cannot go ahead. Nothing was written."""


@dataclass
class Report:
    instructions: int = 0
    kit: int = 0
    sounds: int = 0
    skipped: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _file_hash(path: Path) -> str | None:
    """The hash of the file at `path`, or None when there is no file."""
    return _hash(path.read_bytes()) if path.is_file() else None


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _source_path(source: Path, *parts: str) -> Path:
    path = source
    for part in parts:
        path /= part
        if _is_link(path):
            raise ImportRefused(f"the source is a link, which is not followed: {path}")
    return path


def _source_files(folder: Path, source: Path, skipped: list[str]) -> list[Path]:
    """The files to copy from `folder`. Adds what is left out to `skipped`."""
    files = []
    for path in sorted(folder.iterdir()):
        name = path.relative_to(source).as_posix()
        if _is_link(path):
            skipped.append(f"{name} (link)")
        elif path.is_dir():
            if path.name in SKIPPED_FOLDERS:
                skipped.append(f"{name}/")
            else:
                files += _source_files(path, source, skipped)
        elif path.is_file():
            files.append(path)
        else:
            skipped.append(f"{name} (not a regular file)")
    return files


def _check_destination(data_dir: Path, path: Path) -> None:
    """Refuse a link, or a file or folder in the way, on the way to `path`."""
    current = data_dir
    for part in path.relative_to(data_dir).parts:
        if current.exists() and not current.is_dir():
            raise ImportRefused(f"a file is where a folder must go: {current}")
        current /= part
        if _is_link(current):
            raise ImportRefused(f"will not write through a link: {current}")
    if current.is_dir():
        raise ImportRefused(f"a folder is where a file must go: {current}")


def _read_record(path: Path) -> dict[str, str]:
    """Relative paths and hashes. A missing or unreadable record is empty."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(record, dict):
        return {}
    if not all(isinstance(value, str) for value in record.values()):
        return {}
    return record


def _write(path: Path, content: bytes) -> None:
    """Replace `path` in one step, so it is never left half-written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_record(path: Path, record: dict[str, str]) -> None:
    _write(path, json.dumps(record, indent=2, sort_keys=True).encode())


def import_design(source: Path, data_dir: Path, design: str, force: bool) -> Report:
    """Import one design and the sound library. Both folders must be resolved."""
    if is_within(data_dir, source) or (
        data_dir.exists() and is_within(source, data_dir)
    ):
        raise ImportRefused("AI_VIDEOS_DIR and DATA_DIR must not contain each other")

    report = Report()
    instructions = _source_path(source, "styles", design, "STYLE.md")
    kit = _source_path(source, "_shared", design)
    library = _source_path(source, ".claude", "sfx")
    if not instructions.is_file() and not kit.is_dir():
        raise ImportRefused(
            f"design {design} not found: AI_VIDEOS_DIR has neither "
            f"styles/{design}/STYLE.md nor _shared/{design}/"
        )

    # Keys are paths relative to the folder that holds the record.
    design_files: dict[str, bytes] = {}
    if instructions.is_file():
        design_files["DESIGN.md"] = instructions.read_bytes()
    else:
        report.missing.append(f"styles/{design}/STYLE.md")
    if kit.is_dir():
        for path in _source_files(kit, source, report.skipped):
            design_files[f"kit/{path.relative_to(kit).as_posix()}"] = path.read_bytes()
    else:
        report.missing.append(f"_shared/{design}/")
    sounds: dict[str, bytes] = {}
    if library.is_dir():
        for path in _source_files(library, source, report.skipped):
            name = path.relative_to(library).as_posix()
            if name == RECORD:  # the import keeps its own record there
                report.skipped.append(f".claude/sfx/{name}")
            else:
                sounds[name] = path.read_bytes()
    else:
        report.missing.append(".claude/sfx/")

    design_dir = data_dir / "designs" / design
    sound_dir = data_dir / "sfx"
    targets = [design_dir / name for name in (*design_files, RECORD)]
    if library.is_dir():
        targets += [sound_dir / name for name in (*sounds, RECORD)]
    for target in targets:
        _check_destination(data_dir, target)

    record = _read_record(design_dir / RECORD)
    new_record: dict[str, str] = {}
    design_writes: list[str] = []
    changed: list[str] = []
    for name in sorted(record.keys() | design_files.keys()):
        current = _file_hash(design_dir / name)
        content = design_files.get(name)
        imported = None if content is None else _hash(content)
        if current is None:
            edited = name in record
        else:
            edited = current not in (record.get(name), imported)
        if edited and Path(name).name not in LOCKFILES:
            changed.append(f"designs/{design}/{name}")
        if imported is not None:
            new_record[name] = imported
            if current != imported:
                design_writes.append(name)
        elif current == record[name]:
            # Gone from the source but untouched here: keep watching it.
            new_record[name] = current
    if changed and not force:
        listed = "".join(f"\n  {name}" for name in changed)
        raise ImportRefused(
            f"design {design} was changed after import:{listed}\n"
            "Nothing was written. Use --force to overwrite these files."
        )

    sound_record = _read_record(sound_dir / RECORD)
    sound_writes: list[str] = []
    for name, content in sounds.items():
        current = _file_hash(sound_dir / name)
        imported = _hash(content)
        if current not in (None, imported, sound_record.get(name)):
            report.kept.append(f"sfx/{name}")
            continue
        sound_record[name] = imported
        if current != imported:
            sound_writes.append(name)

    for name in design_writes:
        _write(design_dir / name, design_files[name])
        if name == "DESIGN.md":
            report.instructions += 1
        else:
            report.kit += 1
    _write_record(design_dir / RECORD, new_record)
    if library.is_dir():
        for name in sound_writes:
            _write(sound_dir / name, sounds[name])
            report.sounds += 1
        _write_record(sound_dir / RECORD, sound_record)
    return report
