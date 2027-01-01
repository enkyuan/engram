"""Errors every part of engram reports the same way."""


class NotConfiguredError(Exception):
    """A source or stage cannot run on this machine yet. The message says what would fix it."""


class ChunkGoneError(Exception):
    """A chunk no longer exists: its item changed, so the chunk was dropped to be cut again."""
