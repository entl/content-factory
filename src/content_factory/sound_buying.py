"""Sound effects bought from ElevenLabs, recorded in the voice ledger.

A response is saved as `DATA_DIR/voice/<key>.mp3` and never bought again while
that file is usable.
"""

import hashlib
import json
import math
from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path

from content_factory import elevenlabs
from content_factory.errors import VoiceError
from content_factory.files import write_atomically
from content_factory.ledger import (
    LEDGER_FILE,
    LEDGER_FOLDER,
    Ledger,
    lock,
)
from content_factory.settings import (
    ELEVENLABS_API_KEY,
    ELEVENLABS_MONTHLY_CREDITS,
    SFX_MAX_CREDITS_PER_EPISODE,
    load_settings,
)

# No real request has confirmed the price, so twice the documented 40 credits per
# second is reserved and counted, with a floor for very short sounds.
RESERVE_PER_SECOND = 80
MINIMUM_RESERVE = 200
# Keeps a sound's key apart from the key of any voice row.
_KEY_MARKER = "sound-effect"


@dataclass(frozen=True)
class SoundOrder:
    row: int  # of lines.json
    prompt: str
    seconds: float

    @property
    def key(self) -> str:
        identity = [
            _KEY_MARKER,
            self.prompt,
            float(self.seconds),
            elevenlabs.SOUND_MODEL,
            elevenlabs.SOUND_FORMAT,
        ]
        return hashlib.sha256(json.dumps(identity).encode()).hexdigest()

    @property
    def reserve(self) -> int:
        return max(MINIMUM_RESERVE, math.ceil(RESERVE_PER_SECOND * self.seconds))


@dataclass(frozen=True)
class _Limits:
    api_key: str
    monthly: int
    per_episode: int


def _load_limits() -> _Limits:
    settings = load_settings(
        ELEVENLABS_API_KEY, ELEVENLABS_MONTHLY_CREDITS, SFX_MAX_CREDITS_PER_EPISODE
    )
    api_key = settings[ELEVENLABS_API_KEY].get_secret_value()
    # http.client puts an invalid header value into its error message.
    if not all("!" <= character <= "~" for character in api_key):
        raise VoiceError(
            "ELEVENLABS_API_KEY must be printable ASCII characters without spaces"
        )
    return _Limits(
        api_key,
        settings[ELEVENLABS_MONTHLY_CREDITS],
        settings[SFX_MAX_CREDITS_PER_EPISODE],
    )


class _Purchase:
    """The sounds of one episode, under the voice lock."""

    def __init__(
        self,
        folder: Path,
        episode: str,
        orders: Sequence[SoundOrder],
        usable: Callable[[bytes], bool],
    ) -> None:
        self._folder = folder
        self._episode = episode
        self._usable = usable
        self.ledger = Ledger(folder / LEDGER_FILE)
        # The same sound in two rows is one order.
        self._orders: dict[str, SoundOrder] = {}
        self._rows: dict[str, list[int]] = {}
        for order in orders:
            self._orders.setdefault(order.key, order)
            self._rows.setdefault(order.key, []).append(order.row)
        self.sounds: dict[str, bytes] = {}
        for key in self._orders:
            try:
                body = self._saved(key).read_bytes()
            except FileNotFoundError:
                continue
            if usable(body):
                self.sounds[key] = body

    def _saved(self, key: str) -> Path:
        return self._folder / f"{key}.mp3"

    def missing(self) -> list[str]:
        return [key for key in self._orders if key not in self.sounds]

    def buy(self, rebuy: AbstractSet[str]) -> None:
        self.ledger.require_approval(self.missing(), rebuy)
        if not self.missing():
            return
        limits = _load_limits()
        for key in self.missing():
            # Before the first request this covers every sound still to buy.
            self._check_fits(limits)
            self._buy_one(limits.api_key, key, rebuy)

    def _check_fits(self, limits: _Limits) -> None:
        keys = self.missing()
        needed = sum(self._orders[key].reserve for key in keys)
        rows = ", ".join(f"rows[{row}]" for key in keys for row in self._rows[key])
        for name, limit, used in (
            (
                SFX_MAX_CREDITS_PER_EPISODE.name,
                limits.per_episode,
                self.ledger.episode_credits(self._episode),
            ),
            (
                ELEVENLABS_MONTHLY_CREDITS.name,
                limits.monthly,
                self.ledger.month_credits(),
            ),
        ):
            if needed > limit - used:
                raise VoiceError(
                    f"the sounds for {rows} need {needed} credits, but only "
                    f"{max(limit - used, 0)} are left of {name} ({used} used of "
                    f"{limit}); nothing more was bought"
                )

    def _buy_one(self, api_key: str, key: str, rebuy: AbstractSet[str]) -> None:
        order = self._orders[key]
        number = self.ledger.start(key, order.reserve, self._episode)
        reply = elevenlabs.request_sound(api_key, order.prompt, order.seconds)
        self._record(number, order, reply)

        where = f"rows[{order.row}]"
        if reply.outcome == elevenlabs.NOT_SENT:
            raise VoiceError(
                f"{where}: could not connect to ElevenLabs ({reply.problem}); "
                "nothing was sent for this sound"
            )
        if reply.outcome == elevenlabs.REJECTED:
            raise VoiceError(
                f"{where}: ElevenLabs rejected the sound request ({reply.problem})"
            )
        if reply.outcome == elevenlabs.BOUGHT:
            # Saved before it is checked: what was paid for is never thrown away.
            try:
                write_atomically(self._saved(key), reply.body)
            except OSError:
                pass  # no saved response, so the request stays unresolved
            else:
                if self._usable(reply.body):
                    self.sounds[key] = reply.body
                    return
        # The request just made is not in `rebuy`, so this raises.
        self.ledger.require_approval(self.missing(), rebuy)

    def _record(self, number: str, order: SoundOrder, reply: elevenlabs.Reply) -> None:
        estimated = False
        if reply.outcome == elevenlabs.NOT_SENT:
            credits = 0
        elif reply.outcome == elevenlabs.REJECTED:
            credits = reply.cost or 0
        else:
            credits = max(order.reserve, reply.cost or 0)
            estimated = reply.cost is None or reply.cost < order.reserve
        self.ledger.finish(number, reply.outcome, credits, estimated)


def buy_sounds(
    data_dir: Path,
    episode: str,
    orders: Sequence[SoundOrder],
    rebuy: AbstractSet[str],
    usable: Callable[[bytes], bool],
) -> dict[int, bytes]:
    """The sound of every order, by row; only what has no saved response is bought.

    Raises `Unresolved` for requests that may have been paid for and are not all
    in `rebuy`, and `VoiceError` when a sound cannot be had within the limits.
    """
    folder = data_dir / LEDGER_FOLDER
    folder.mkdir(exist_ok=True)
    with lock(folder):
        purchase = _Purchase(folder, episode, orders, usable)
        purchase.buy(rebuy)
        return {order.row: purchase.sounds[order.key] for order in orders}
