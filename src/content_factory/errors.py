"""The errors a command shows the user."""


class VoiceError(Exception):
    """A refusal or failure of `voice`. The message is one line with no secret."""


class StorageError(Exception):
    """A database failure. The message is one line with no password or address."""
