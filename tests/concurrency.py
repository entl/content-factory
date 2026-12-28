"""Make two transactions overlap."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial

from test_storage import wait_until_blocked

from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.repositories import OpenStore, Store


def overlapping(database: Secret, other: threading.Thread) -> OpenStore:
    """A store opener that starts `other` while its own transaction is open.

    The first store it gives commits only after `other` waits for a lock that
    this transaction holds.
    """
    plain = partial(open_store, database)
    started = False

    @contextmanager
    def held_open() -> Iterator[Store]:
        nonlocal started
        with plain() as store:
            yield store
            if not started:
                started = True
                other.start()
                wait_until_blocked(database)

    return held_open
