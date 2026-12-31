"""The design jobs' folders in `DATA_DIR/design-jobs`, and the way to `designs/`.

A job's folder holds, in `work/`, what the kit builder makes and, in `material/`,
what the owner was shown, apart from each other. `designs/` gets a design only
as a whole, by one rename.
"""

import os
import shutil
import stat
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from content_factory.design_jobs import rules
from content_factory.design_jobs.ports import UnusableKit
from content_factory.files import is_link, write_atomically
from content_factory.production.designs import IncompleteDesign, read_design
from content_factory.production.episode import Design
from content_factory.production.ports import StepFailed

FOLDER = "design-jobs"
_MATERIAL = "material"
_WORK = "work"
_STAGING = "publish"
_MOVED = ("kit", "render.json")
DESIGN_FILE = "DESIGN.md"


class DiskWorkshop:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._designs = data_dir / "designs"

    def folder(self, job_id: int) -> Path:
        folder = self._job_folder(job_id) / _WORK
        if is_link(folder):
            raise StepFailed(f"{FOLDER}/{job_id}/{_WORK} is a link")
        folder.mkdir(exist_ok=True)
        return folder

    def _job_folder(self, job_id: int) -> Path:
        folder = self._data_dir / FOLDER / str(job_id)
        if is_link(folder):
            raise StepFailed(f"{FOLDER}/{job_id} is a link")
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def demo_folder(self, job_id: int) -> Path:
        return self.folder(job_id) / "demo"

    def stills_folder(self, job_id: int) -> Path:
        return self.folder(job_id) / "stills"

    def emptied_stills_folder(self, job_id: int) -> Path:
        """Without what a role with a shell or an earlier render may have left."""
        folder = self.stills_folder(job_id)
        _delete(folder)
        folder.mkdir()
        return folder

    def stills(self, job_id: int) -> tuple[Path, ...]:
        return tuple(sorted(self.stills_folder(job_id).glob("*.jpg")))

    def shown_stills(self, job_id: int, round_number: int) -> tuple[Path, ...]:
        self._job_folder(job_id)  # refuses a link
        folder = self._data_dir / self.material(job_id, round_number)
        return tuple(sorted(each for each in folder.glob("*.jpg") if not is_link(each)))

    def write_design(self, job_id: int, specification: str) -> None:
        write_atomically(self.folder(job_id) / DESIGN_FILE, specification.encode())

    def checked_kit(self, job_id: int) -> Design:
        folder = self.folder(job_id)
        for name in _MOVED:
            if is_link(folder / name):
                raise UnusableKit(f"{name} is a link")
        try:
            design = read_design(folder)
        except IncompleteDesign as error:
            raise UnusableKit(str(error)) from None
        if not any("{name}" in argument for argument in design.render_command):
            raise UnusableKit("the command in render.json has no {name}")
        # The folder is gone after approval, so nothing may be found through it.
        job_folder = folder.parent
        forbidden = {_comparable(job_folder), _comparable(job_folder.resolve())}
        if any(
            path in _comparable(argument)
            for argument in design.render_command
            for path in forbidden
        ):
            raise UnusableKit(
                "the command in render.json holds the job folder's path: use {design}"
            )
        if not self.demo_folder(job_id).is_dir():
            raise UnusableKit("the demo/ folder of the demo episode is missing")
        return design

    def material(self, job_id: int, round_number: int) -> str:
        return f"{FOLDER}/{job_id}/{_MATERIAL}/round-{round_number}"

    def text_material(self, job_id: int, round_number: int) -> str:
        return f"{self.material(job_id, round_number)}-text"

    def show_text(self, job_id: int, round_number: int, specification: str) -> str:
        material = self.text_material(job_id, round_number)
        self._new_material(material, specification)
        return material

    def show(
        self, job_id: int, round_number: int, specification: str, comparison: str
    ) -> str:
        material = self.material(job_id, round_number)
        folder = self._new_material(material, specification)
        (folder / "comparison.md").write_bytes(comparison.encode())
        for still in self.stills(job_id):
            shutil.copyfile(still, folder / still.name)
        return material

    def _new_material(self, material: str, specification: str) -> Path:
        folder = self._data_dir / material
        # A cut-off attempt may have left a part.
        _delete(folder)
        folder.mkdir(parents=True)
        (folder / DESIGN_FILE).write_bytes(specification.encode())
        return folder

    def free_name(self, wanted: str, reserved: Iterable[str]) -> str:
        designs = self._designs.iterdir() if self._designs.is_dir() else iter(())
        return rules.free_name(wanted, [*reserved, *(each.name for each in designs)])

    def is_published(self, job_id: int, name: str) -> bool:
        # Both gone only once the rename was made.
        return (
            not os.path.lexists(self._job_folder(job_id) / _STAGING)
            and not os.path.lexists(self.folder(job_id) / "kit")
            and (self._designs / name).is_dir()
        )

    def publish(self, job_id: int, name: str, specification: str) -> None:
        folder = self.folder(job_id)
        staging = self._job_folder(job_id) / _STAGING
        if is_link(staging):
            raise StepFailed(f"{_STAGING} is a link")
        staging.mkdir(exist_ok=True)
        for part in _MOVED:
            source = folder / part
            if is_link(source):
                raise StepFailed(f"{part} is a link")
            if source.exists():
                os.replace(source, staging / part)
        # As the owner saw it, whatever became of the file meanwhile.
        _delete(staging / DESIGN_FILE)
        write_atomically(staging / DESIGN_FILE, specification.encode())
        try:
            read_design(staging)
        except IncompleteDesign as error:
            raise StepFailed(str(error)) from None
        self._designs.mkdir(exist_ok=True)
        target = self._designs / name
        if os.path.lexists(target):
            raise StepFailed(f"designs/{name} exists")
        os.rename(staging, target)

    def clear(self, job_id: int) -> None:
        for entry in self._job_folder(job_id).iterdir():
            if entry.name != _MATERIAL:
                _delete(entry)


def _comparable(path: object) -> str:
    """A path as text that is the same however its separators and case are."""
    return str(path).replace("\\", "/").casefold()


def _delete(path: Path) -> None:
    """Delete what is there. A link is removed, never what it leads to."""
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return
    if path.is_junction():
        os.rmdir(path)
    elif stat.S_ISDIR(mode):
        # rmtree does not go through links either.
        shutil.rmtree(path, onexc=_delete_read_only)
    else:
        path.unlink()


def _delete_read_only(
    delete: Callable[..., Any], path: str, error: BaseException
) -> None:
    """Windows refuses to delete read-only files, as installed packages have."""
    if not isinstance(error, PermissionError) or is_link(Path(path)):
        raise error
    os.chmod(path, stat.S_IWRITE)
    delete(path)
