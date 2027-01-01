"""Errors every part of engram reports the same way."""


class NotConfiguredError(Exception):
    """A source or stage cannot run on this machine yet. The message says what would fix it."""
