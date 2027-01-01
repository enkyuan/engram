"""The contract every source adapter fulfils."""

import os
from collections.abc import Iterable
from datetime import datetime
from typing import Protocol

from engram_core.models import Item


class NotConfiguredError(Exception):
    """The adapter cannot run on this machine yet. The message says what would fix it."""


def setting(name: str) -> str:
    """Read a required setting from the environment."""
    value = os.environ.get(name)
    if not value:
        raise NotConfiguredError(f"set {name}")
    return value


class Adapter(Protocol):
    """A source of Items. Each adapter has its own `source` name."""

    source: str

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        """Yield the source's items, built with `Item.capture`.

        `since` is when this source's newest stored item was captured, or None
        on a first sync. An adapter that can ask its source for changes uses it
        to skip the rest; any other adapter yields everything, and the store
        skips what it has already seen.

        Raise `NotConfiguredError` when the source is not set up on this machine.
        """
        ...
