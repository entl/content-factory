"""The design library as the API shows it."""

from typing import Any

from content_factory.api.design_jobs import DesignJobViews
from content_factory.api.file_rules import MEDIA_TYPES, ServedFile
from content_factory.api.views import DesignPictureView, DesignView
from content_factory.design_library.library import DesignLibrary


class DesignViews:
    def __init__(self, library: DesignLibrary, jobs: DesignJobViews) -> None:
        self._library = library
        self._jobs = jobs

    def every(self) -> list[DesignView]:
        jobs = self._jobs.newest_by_design()
        return [
            DesignView(
                id=design.design_id,
                name=design.name,
                description=design.description,
                status=design.status,
                pictures=[
                    DesignPictureView(each.id, each.kind, each.source)
                    for each in design.pictures
                ],
                links=_links(design.brief),
                job=jobs.get(design.design_id),
            )
            for design in self._library.designs()
        ]

    def picture(self, design_id: str, picture_id: str) -> ServedFile | None:
        """Only a listed picture of a listed design: no path comes from outside."""
        design = self._library.find(design_id)
        for each in () if design is None else design.pictures:
            if str(each.id) == picture_id:
                return ServedFile(each.path, MEDIA_TYPES[each.path.suffix.lower()])
        return None


def _links(brief: Any) -> list[str]:
    """The addresses of a stored brief; none when it has another form."""
    try:
        return [str(each["address"]) for each in brief["references"]]
    except (KeyError, TypeError):
        return []
