"""Which status a design of the library has, and which names and pictures fit."""

from collections.abc import Iterable

from content_factory.storage.records import DesignEntryStatus

MAX_NAME_LENGTH = 100
MAX_REFERENCE_PICTURES = 12
# Not built yet: no episode can be made in it.
UNBUILT: frozenset[DesignEntryStatus] = frozenset({"proposed", "being_made"})


def shown_status(
    stored: DesignEntryStatus | None, *, usable: bool
) -> DesignEntryStatus | None:
    """`stored` is None without an entry. None: the design is not listed."""
    if stored == "archived":
        return "archived"
    if usable:
        return "ready"
    # A stored `ready` has lost its folder, and no other status fits it.
    return None if stored == "ready" else stored


def restored_status(*, has_brief: bool, usable: bool) -> DesignEntryStatus:
    """What an archived design becomes. One without a folder can be built again."""
    return "proposed" if has_brief and not usable else "ready"


def is_name_taken(name: str, others: Iterable[str]) -> bool:
    """Letter case makes no difference."""
    wanted = name.casefold()
    return any(other.casefold() == wanted for other in others)
