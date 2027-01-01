"""The one shape every source adapter emits."""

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
