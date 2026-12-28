"""The `voice` command's logic, as the `VoiceShop` of one episode."""

from collections.abc import Set as AbstractSet

from content_factory.voice import Quote, quote_voice, voice


class ElevenLabsVoiceShop:
    def __init__(self, serial: str, episode: str) -> None:
        self._serial = serial
        self._episode = episode

    def quote(self) -> Quote:
        return quote_voice(self._serial, self._episode)

    def buy(self, approved: AbstractSet[str]) -> None:
        voice(self._serial, self._episode, resend=False, approved=approved)
