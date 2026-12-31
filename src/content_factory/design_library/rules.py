"""Which status a design of the library has."""

from content_factory.storage.records import DesignEntryStatus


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
