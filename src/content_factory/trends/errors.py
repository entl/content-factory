"""Why the trend store refuses. No message holds text from a trend file."""


class TrendError(Exception):
    """A refusal of the trend store."""


class InvalidTrend(TrendError):
    """A value or a document that does not fit the trend format."""


class TrendExists(TrendError):
    """The trend is already active: update it instead of adding it."""


class TrendNotActive(TrendError):
    """There is no active trend of this name."""


class TrendNotFading(TrendError):
    """Only a fading trend is archived."""


class TrendAlreadyArchived(TrendError):
    """The archive already holds a trend of this name."""


class UnusableTrendFile(TrendError):
    """A damaged file or a link is where an operation needs a trend. It stays."""


class TrendsBusy(TrendError):
    """Another process is changing the trends."""
