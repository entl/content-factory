"""The pipeline's voice: `voice.py`, behind the checks of the serial's cast."""

from collections.abc import Set as AbstractSet

from content_factory.ledger import Unresolved
from content_factory.lines import read_lines
from content_factory.pipeline.ports import Casting, UnknownPurchase
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import Quote, StepFailed
from content_factory.settings import SettingsError
from content_factory.voice import buy_take, quote_voice


class LedgerVoice:
    """Buys with the same limits, ledger and saved responses as the `voice` command."""

    def __init__(self, casting: Casting) -> None:
        self._casting = casting

    def buy(self, paths: EpisodePaths, take: int, rebuy: AbstractSet[str]) -> None:
        # Saved rows are reused by their content, so the take number is not needed.
        problem = self._casting.cast(paths).problem(read_lines(paths.lines))
        if problem is not None:
            raise StepFailed(problem)
        try:
            buy_take(paths.slug, paths.episode_id, rebuy)
        except Unresolved as unresolved:
            raise UnknownPurchase(unresolved.requests) from None
        except SettingsError as error:
            raise StepFailed(str(error)) from None

    def price(self, paths: EpisodePaths) -> Quote:
        try:
            return quote_voice(paths.slug, paths.episode_id)
        except SettingsError as error:
            raise StepFailed(str(error)) from None
