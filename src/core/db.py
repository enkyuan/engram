"""The SQLite store: opening it, and storing and searching items."""

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

import sqlite_vec

from engram.core.models import EVERYTHING, Hit, Item, Scope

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

# Pond saves with no URL used to be identified by their text, so an edited save became a
# second item beside the first. They are identified by Pond's own id now. The rows stored
# under the old ids are removed, with everything cut from them; the next sync stores each
# save again. No other source had such items.
_TEXT_KEYED = "SELECT id FROM items WHERE source = 'pond' AND url IS NULL"
_TEXT_KEYED_CHUNKS = f"SELECT id FROM chunks WHERE item_id IN ({_TEXT_KEYED})"
_DROP_TEXT_KEYED = (
    f"DELETE FROM reviews WHERE chunk_id IN ({_TEXT_KEYED_CHUNKS})",
    f"DELETE FROM cards WHERE chunk_id IN ({_TEXT_KEYED_CHUNKS})",
    f"DELETE FROM chunk_vectors WHERE chunk_id IN ({_TEXT_KEYED_CHUNKS})",
    f"DELETE FROM chunks WHERE item_id IN ({_TEXT_KEYED})",
    f"DELETE FROM chunked_items WHERE item_id IN ({_TEXT_KEYED})",
    f"DELETE FROM item_versions WHERE id IN ({_TEXT_KEYED})",
    "DELETE FROM items WHERE source = 'pond' AND url IS NULL",
)

# Changes to rows already stored, each run once: the database's `user_version` counts
# how many of these it has had.
_UPGRADES = (_DROP_TEXT_KEYED,)

# Scoped queries share these named parameters; see `scope_params`.
_SEARCH = """
SELECT items.id, items.source, items.url, items.content_hash, items.text,
       items.captured_at, items.method,
       snippet(items_fts, 0, '', '', ' … ', 64) AS excerpt
FROM items_fts
JOIN items ON items.pk = items_fts.rowid
WHERE items_fts MATCH :match
  AND (:source IS NULL OR items.source = :source)
  AND (:since IS NULL OR items.captured_at >= :since)
  AND (:goal IS NULL OR items.id IN (SELECT item_id FROM chunks WHERE goal = :goal))
ORDER BY items_fts.rank
LIMIT :limit
"""

# Words too common to tell one item from another (Lucene's English stop words). A query
# made only of these is searched as it stands.
_STOP_WORDS = frozenset(
    "a an and are as at be but by for if in into is it no not of on or such that the "  # noqa: SIM905
    "their then there these they this to was will with".split()
)


def connect(path: Path) -> sqlite3.Connection:
    """Open the database at `path`, creating the file and schema if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.execute("PRAGMA foreign_keys = ON")
    schema = resources.files("engram.core").joinpath("schema.sql").read_text()
    made = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'items_fts'").fetchone()
    if made is not None and "porter" not in made["sql"]:
        # A word index made before stemming is replaced and refilled from the items. It is
        # one transaction, so an upgrade that is cut short leaves the old index in place.
        schema = (
            "BEGIN IMMEDIATE; DROP TABLE IF EXISTS items_fts;"
            f"{schema}"
            "INSERT INTO items_fts (items_fts) VALUES ('rebuild'); COMMIT;"
        )
    try:
        conn.executescript(schema)
        _upgrade(conn)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def _upgrade(conn: sqlite3.Connection) -> None:
    """Run the upgrades this database has not had, in one transaction with their count."""
    (done,) = conn.execute("PRAGMA user_version").fetchone()
    if done >= len(_UPGRADES):
        return
    with conn:
        # The count is read again under the write lock, so two processes opening the
        # database together never run the same upgrade twice.
        conn.execute("BEGIN IMMEDIATE")
        (done,) = conn.execute("PRAGMA user_version").fetchone()
        for number, statements in enumerate(_UPGRADES[done:], start=done + 1):
            for statement in statements:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {number}")


def upsert_items(conn: sqlite3.Connection, items: Iterable[Item]) -> int:
    """Store items in one transaction and return how many were new or changed.

    An item whose content is unchanged is skipped, so reruns are free. Changed
    content replaces the current row, the old version is kept, and the item's chunks
    are dropped so that it is cut again.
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


def search(
    conn: sqlite3.Connection, query: str, limit: int = 10, scope: Scope = EVERYTHING
) -> list[Hit]:
    """Return the items in `scope` whose text has any word of `query`, best match first.

    Matches are ranked by BM25, so an item with more of the words, or rarer ones, comes first.
    """
    words = re.findall(r"\w+", query.lower())
    words = [word for word in words if word not in _STOP_WORDS] or words
    if not words:
        return []
    params = scope_params(scope) | {"match": _match_any_word(words), "limit": limit}
    return [
        Hit(to_item(row), " ".join(row["excerpt"].split())) for row in conn.execute(_SEARCH, params)
    ]


def scope_params(scope: Scope) -> dict[str, str | None]:
    """Return the named parameters a scoped query takes."""
    since = scope.since.astimezone(UTC).isoformat() if scope.since else None
    return {"source": scope.source, "since": since, "goal": scope.goal}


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


def _match_any_word(words: Iterable[str]) -> str:
    """Quote each word so FTS5 reads it as a plain word, not as query syntax such as OR."""
    return " OR ".join(f'"{word}"' for word in words)
