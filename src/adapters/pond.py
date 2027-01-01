"""Pond: reads saves straight from a Pond library folder.

A library keeps one folder per save at `items/<id>.info/`, each holding an
`info.json` record. The field names follow Pond's own reader (info schema 4).
"""

import json
import logging
import os
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from engram.core.errors import NotConfiguredError
from engram.core.models import Item

DEFAULT_LIBRARY = Path.home() / "Pond" / "My Pond.pond"

_log = logging.getLogger(__name__)


def library_path() -> Path:
    """Where the Pond library is expected: ENGRAM_POND_LIBRARY, or Pond's own default."""
    return Path(os.environ.get("ENGRAM_POND_LIBRARY", DEFAULT_LIBRARY))


class Pond:
    source = "pond"

    def __init__(self, library: Path | None = None) -> None:
        self._library = library

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        library = self._library or library_path()
        items = library / "items"
        if not items.is_dir():
            raise NotConfiguredError(f"no Pond library at {library}; set ENGRAM_POND_LIBRARY")
        for record in sorted(items.glob("*.info/info.json")):
            item = self._read(record)
            if item:
                yield item

    def _read(self, record: Path) -> Item | None:
        try:
            info = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _log.warning("Skipping unreadable Pond save %s", record.parent.name)
            return None
        if not isinstance(info, dict) or info.get("deletedAt"):
            return None
        text = _text(info)
        if not text:
            return None
        return Item.capture(
            source=self.source,
            url=_string(info, "url") or None,
            key=record.parent.name.removesuffix(".info"),
            text=text,
            captured_at=_saved_at(info, record),
            method="folder",
        )


def _string(info: dict, key: str) -> str:
    value = info.get(key)
    return value.strip() if isinstance(value, str) else ""


def _text(info: dict) -> str:
    """Join the save's title, description and the owner's notes.

    Pond derives a post's title from the first line of its text, so a title that
    only repeats the start of the description is left out.
    """
    title, description, notes = (_string(info, key) for key in ("title", "description", "notes"))
    if description.startswith(title.removesuffix("…").rstrip()):
        title = ""
    return "\n\n".join(part for part in (title, description, notes) if part)


def _saved_at(info: dict, record: Path) -> datetime:
    for key in ("savedAt", "createdAt"):
        try:
            return datetime.fromisoformat(_string(info, key))
        except ValueError:
            continue
    return datetime.fromtimestamp(record.stat().st_mtime, UTC)
