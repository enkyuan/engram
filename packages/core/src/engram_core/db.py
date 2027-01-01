"""The SQLite store: opening it, and storing and searching items."""

import sqlite3
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

import sqlite_vec

from engram_core.models import Item

_UPSERT = """
INSERT INTO items (id, content_hash, source, url, text, captured_at, method)
VALUES (:id, :content_hash, :source, :url, :text, :captured_at, :method)
ON CONFLICT (id) DO UPDATE SET
    content_hash = excluded.content_hash,
    source = excluded.source,
    url = excluded.url,
    text = excluded.text,
    captured_at = excluded.captured_at,
    method = excluded.method
WHERE items.content_hash != excluded.content_hash
"""

_SEARCH = """
SELECT items.id, items.source, items.url, items.content_hash, items.text,
       items.captured_at, items.method
FROM items_fts
JOIN items ON items.pk = items_fts.rowid
WHERE items_fts MATCH ?
ORDER BY items_fts.rank
LIMIT ?
"""


def connect(path: Path) -> sqlite3.Connection:
    """Open the database at `path`, creating the file and schema if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(resources.files("engram_core").joinpath("schema.sql").read_text())
    return conn


def upsert_items(conn: sqlite3.Connection, items: Iterable[Item]) -> int:
    """Store items in one transaction and return how many were new or changed.

    An item whose content is unchanged is skipped, so reruns are free. Changed
    content replaces the current row and the old version is kept.
    """
    changed = 0
    with conn:
        for item in items:
            row = asdict(item) | {"captured_at": item.captured_at.astimezone(UTC).isoformat()}
            changed += conn.execute(_UPSERT, row).rowcount
    return changed


def latest_capture(conn: sqlite3.Connection, source: str) -> datetime | None:
    """Return when the newest stored item from `source` was captured, if there is one."""
    (latest,) = conn.execute(
        "SELECT max(captured_at) FROM items WHERE source = ?", (source,)
    ).fetchone()
    return datetime.fromisoformat(latest) if latest else None


def search(conn: sqlite3.Connection, query: str, limit: int = 10) -> list[Item]:
    """Return the items whose text contains every word of `query`, best match first."""
    rows = conn.execute(_SEARCH, (_match_all_words(query), limit))
    return [to_item(row) for row in rows]


def to_item(row: sqlite3.Row) -> Item:
    """Build an Item from a row that selects the item columns under their own names."""
    return Item(
        id=row["id"],
        source=row["source"],
        url=row["url"],
        content_hash=row["content_hash"],
        text=row["text"],
        captured_at=datetime.fromisoformat(row["captured_at"]),
        method=row["method"],
    )


def _match_all_words(query: str) -> str:
    """Quote each word so FTS5 reads user input as plain words, not query syntax."""
    return " ".join('"' + word.replace('"', '""') + '"' for word in query.split())
