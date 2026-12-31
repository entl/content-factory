"""The design library as the API shows it."""

from content_factory.api.file_rules import MEDIA_TYPES, ServedFile
from content_factory.api.views import DesignPictureView, DesignView
from content_factory.design_library.library import DesignLibrary


class DesignViews:
    def __init__(self, library: DesignLibrary) -> None:
        self._library = library

    def every(self) -> list[DesignView]:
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
            )
            for design in self._library.designs()
        ]

    def picture(self, design_id: str, picture_id: str) -> ServedFile | None:
        """Only a listed picture of a listed design: no path comes from outside."""
        for design in self._library.designs():
            if design.design_id != design_id:
                continue
            for each in design.pictures:
                if str(each.id) == picture_id:
                    return ServedFile(each.path, MEDIA_TYPES[each.path.suffix.lower()])
        return None
