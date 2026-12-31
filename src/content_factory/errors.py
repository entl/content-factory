"""The errors a command shows the user."""


class VoiceError(Exception):
    """A refusal or failure of `voice`. The message is one line with no secret."""


class StorageError(Exception):
    """A database failure. The message is one line with no password or address."""


class UnstorableValue(StorageError):
    """The database refuses a value, so trying again cannot help."""


class MaterialError(Exception):
    """A decision's material is not a path inside DATA_DIR."""


class InstructionsError(Exception):
    """A request for changes does not say what to change."""


class TelegramBotError(Exception):
    """The bot cannot run. The message is one line with no secret."""


class SerialLimitError(Exception):
    """No further serial may start now. The message says why."""


class ServeError(Exception):
    """The API cannot be served. The message is one line with no secret."""


class StartupRefused(Exception):
    """`serve` lacks something. Each problem is one line with no setting's value."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class BackupError(Exception):
    """A backup or restore failed. The message is one line with no secret."""


class DesignStillsRunning(Exception):
    """Another `render-design-stills` works on the same `DATA_DIR`."""
