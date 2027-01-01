"""The shapes everything else passes around: items, the chunks cut from them, and search results."""

from dataclasses import dataclass
from datetime import datetime
from typing import Self

from engram.core.dedupe import canonical_url, content_hash, item_id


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
        key: str | None = None,
    ) -> Self:
        """Build an Item, deriving its id and hash so every adapter dedupes the same way.

        `source` names the adapter ("pond", "craft"); `method` names how the item
        was obtained ("folder", "api", "applescript"). `key` is the source's own id
        for the thing; pass it when the source has one, so that a thing with no URL
        stays the same item when it is edited.
        """
        digest = content_hash(text)
        return cls(
            id=item_id(source, url, digest, key),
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
    question: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Hit:
    """One search result: an item and the passage of it that matched."""

    item: Item
    excerpt: str


@dataclass(frozen=True, slots=True)
class Scope:
    """Which items a search may return. A field left as None allows everything."""

    source: str | None = None
    since: datetime | None = None
    goal: str | None = None


EVERYTHING = Scope()
