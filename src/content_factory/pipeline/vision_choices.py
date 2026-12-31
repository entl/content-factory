"""The designs the owner may choose when approving a vision."""

from dataclasses import dataclass

from content_factory.design_library.library import DesignLibrary, LibraryDesign
from content_factory.pipeline.idea_designs import IdeaDesigns
from content_factory.storage.records import Decision, Idea, Serial
from content_factory.storage.repositories import OpenStore, Store


@dataclass(frozen=True)
class DesignOption:
    id: str
    name: str
    built: bool  # False: proposed or being made
    available: bool  # False: it has no picture to build it from


@dataclass(frozen=True)
class VisionChoice:
    selected: str  # the design the vision is written for
    suggested: str | None  # by the researcher
    options: list[DesignOption]  # archived ones are not among them


class VisionChoices:
    def __init__(
        self, open_store: OpenStore, library: DesignLibrary, ideas: IdeaDesigns
    ) -> None:
        self._open_store = open_store
        self._library = library
        self._ideas = ideas

    def of(self, decision: Decision) -> VisionChoice | None:
        """None unless the decision approves a vision."""
        found = self._vision_of(decision)
        if found is None:
            return None
        serial, idea = found
        assert serial.design_id is not None
        options = [
            _option(design)
            for design in self._library.designs()
            if design.status != "archived"
        ]
        if not any(each.id == serial.design_id for each in options):
            options.insert(0, self._unlisted(serial.design_id))
        suggested = None if idea is None else self._ideas.suggested(idea)
        return VisionChoice(serial.design_id, suggested, options)

    def refusal(self, decision: Decision, chosen: str | None) -> str | None:
        """Why the approval cannot be taken with that design, or None."""
        found = self._vision_of(decision)
        if found is None:
            return None if chosen is None else "this decision has no design to choose"
        serial, _ = found
        target = chosen or serial.design_id
        assert target is not None
        design = self._library.find(target)
        if target == serial.design_id:
            # A serial keeps a built design; an archived proposal is never built.
            gone = design is not None and design.status == "archived"
            if gone and design is not None and not design.usable:
                return f"the design {design.name} was archived: choose another one"
            return None
        if design is None or design.status == "archived":
            return f"the design {target} is no longer available"
        if not _option(design).available:
            return f"the design {design.name} has no picture, so it cannot be built"
        return None

    def _unlisted(self, design_id: str) -> DesignOption:
        """The vision's own design, such as one an idea's job has yet to make."""
        design = self._library.find(design_id)
        if design is None:
            return DesignOption(design_id, design_id, built=False, available=True)
        return _option(design)

    def _vision_of(self, decision: Decision) -> tuple[Serial, Idea | None] | None:
        if decision.kind != "approval" or decision.serial_id is None:
            return None
        with self._open_store() as store:
            if not _asks_about_vision(store, decision.serial_id, decision):
                return None
            serial = store.serials.get_by_id(decision.serial_id)
            ideas = store.ideas.list_all()
        if serial is None or serial.design_id is None:
            return None
        idea = next((each for each in ideas if each.serial_id == serial.id), None)
        return serial, idea


def _asks_about_vision(store: Store, serial_id: int, decision: Decision) -> bool:
    return any(
        run.id == decision.step_run_id and run.step == "vision"
        for run in store.step_runs.list_for_serial(serial_id)
    )


def _option(design: LibraryDesign) -> DesignOption:
    return DesignOption(
        design.design_id,
        design.name,
        built=not design.is_unbuilt,
        available=not design.is_unbuilt or bool(design.pictures),
    )
