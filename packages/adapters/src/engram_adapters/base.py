"""The contract every source adapter fulfils."""

from collections.abc import Iterable
from typing import Protocol

from engram_core.models import Item


class Adapter(Protocol):
    """A source of Items. One module per source, one class per module."""

    source: str

    def fetch(self) -> Iterable[Item]:
        """Yield every item the source currently holds.

        Must be safe to rerun: build items with `Item.capture` and the store
        skips whatever it has already seen.
        """
        ...
