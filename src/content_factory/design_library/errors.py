"""Why the library was not changed. The messages are shown to the owner."""


class UnknownDesign(Exception):
    """The library has no such design or picture."""


class RefusedChange(Exception):
    """The library's state does not allow the change."""


class NameTaken(RefusedChange):
    """Another entry uses the name."""


class InvalidDesign(Exception):
    """What was sent cannot be taken."""
