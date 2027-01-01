"""The shapes everything else passes around: captured items and the chunks cut from them."""

from dataclasses import dataclass
from datetime import datetime
from typing import Self

from engram_core.dedupe import canonical_url, content_hash, item_id


@dataclass(frozen=True, slots=True)
class Item:
    """One captured thing: a bookmark, a note, a document, a transcript."""

    id: str
    source: str
    url: str | None
    content_hash: str
    text: str
    captured_at: datetime
    method: str

    @classmethod
    def capture(
        cls,
        *,
        source: str,
        text: str,
        captured_at: datetime,
        method: str,
        url: str | None = None,
    ) -> Self:
        """Build an Item, deriving its id and hash so every adapter dedupes the same way.

        `source` names the adapter ("pond", "craft"); `method` names how the item
        was obtained ("folder", "api", "applescript").
        """
        digest = content_hash(text)
        return cls(
            id=item_id(source, url, digest),
            source=source,
            url=canonical_url(url) if url else None,
            content_hash=digest,
            text=text,
            captured_at=captured_at,
            method=method,
        )


@dataclass(frozen=True, slots=True)
class Chunk:
    """One idea cut from an item, small enough to reread and to remember."""

    id: str
    item: Item
    title: str
    gist: str
    goal: str | None
    why: str | None
    question: str | None
    created_at: datetime
