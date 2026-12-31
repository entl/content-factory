"""The owner's changes of the design library, from what a client may send."""

from collections.abc import Sequence
from dataclasses import asdict

from content_factory.analysis.errors import RefusedResult
from content_factory.analysis.proposals import MAX_REFERENCES, design_brief
from content_factory.api.inputs import InvalidInput, clean_text
from content_factory.design_library.editor import LibraryEditor, NewProposal
from content_factory.design_library.rules import MAX_NAME_LENGTH

_OWNER_NOTE = "added by the owner"


class DesignChanges:
    def __init__(self, editor: LibraryEditor) -> None:
        self._editor = editor

    def propose(
        self,
        name: str,
        description: str,
        brief: dict[str, str],
        links: Sequence[str],
    ) -> str:
        """The new design's id. Raises `InvalidInput` and `NameTaken`."""
        if len(links) > MAX_REFERENCES:
            raise InvalidInput(f"there are more than {MAX_REFERENCES} links")
        references = [
            {"address": each.strip(), "note": _OWNER_NOTE}
            for each in links
            if each.strip()
        ]
        try:
            checked = design_brief(
                {**brief, "references": references}, min_references=0
            )
        except RefusedResult as error:
            raise InvalidInput(str(error)) from None
        return self._editor.propose(
            NewProposal(
                _name(name),
                clean_text(description, "the description"),
                asdict(checked),
                "owner",
            )
        )

    def rename(self, design_id: str, name: str, description: str) -> None:
        """A blank description removes it. Raises as the editor does."""
        text = (
            clean_text(description, "the description") if description.strip() else None
        )
        self._editor.rename(design_id, _name(name), text)

    def add_picture(self, design_id: str, content: bytes) -> None:
        self._editor.add_picture(design_id, content)

    def replace_picture(self, design_id: str, picture_id: str, content: bytes) -> None:
        self._editor.replace_picture(design_id, picture_id, content)

    def archive(self, design_id: str) -> None:
        self._editor.archive(design_id)

    def restore(self, design_id: str) -> None:
        self._editor.restore(design_id)


def _name(name: str) -> str:
    """One line."""
    cleaned = " ".join(clean_text(name, "the name").split())
    if len(cleaned) > MAX_NAME_LENGTH:
        raise InvalidInput(f"the name is longer than {MAX_NAME_LENGTH} characters")
    return cleaned
