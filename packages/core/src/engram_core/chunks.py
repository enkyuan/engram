"""Storing chunks and their vectors, and finding chunks again."""

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

import sqlite_vec

from engram_core.db import to_item
from engram_core.models import Chunk, Item

# Every query that returns chunks selects these, so a chunk always carries its source item.
CHUNK_AND_ITEM = """
    chunks.id AS chunk_id, chunks.title, chunks.gist, chunks.goal, chunks.why,
    chunks.question, chunks.created_at,
    items.id, items.source, items.url, items.content_hash, items.text,
    items.captured_at, items.method
FROM chunks
JOIN items ON items.id = chunks.item_id
"""


def unchunked_items(conn: sqlite3.Connection, min_chars: int, max_chars: int) -> list[Item]:
    """Return items never cut into chunks whose text length is within the given bounds."""
    rows = conn.execute(
        """
        SELECT items.* FROM items
        LEFT JOIN chunked_items ON chunked_items.item_id = items.id
        WHERE chunked_items.item_id IS NULL AND length(items.text) BETWEEN ? AND ?
        ORDER BY items.captured_at
        """,
        (min_chars, max_chars),
    )
    return [to_item(row) for row in rows]


def save_chunks(conn: sqlite3.Connection, item: Item, chunks: Sequence[Chunk]) -> None:
    """Store an item's chunks and mark the item as done, even when it yielded none."""
    with conn:
        conn.executemany(
            "INSERT INTO chunks (id, item_id, title, gist, goal, why, question, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (c.id, item.id, c.title, c.gist, c.goal, c.why, c.question, _utc(c.created_at))
                for c in chunks
            ],
        )
        conn.execute(
            "INSERT INTO chunked_items (item_id, content_hash) VALUES (?, ?)",
            (item.id, item.content_hash),
        )


def unembedded(conn: sqlite3.Connection) -> list[Chunk]:
    """Return chunks that have no vector yet."""
    rows = conn.execute(
        f"SELECT {CHUNK_AND_ITEM} WHERE chunks.id NOT IN (SELECT chunk_id FROM chunk_vectors)"
    )
    return [to_chunk(row) for row in rows]


def save_vectors(conn: sqlite3.Connection, vectors: Iterable[tuple[str, Sequence[float]]]) -> None:
    """Store one vector per chunk id."""
    with conn:
        conn.executemany(
            "INSERT INTO chunk_vectors (chunk_id, embedding) VALUES (?, ?)",
            [
                (chunk_id, sqlite_vec.serialize_float32(list(vector)))
                for chunk_id, vector in vectors
            ],
        )


def nearest(conn: sqlite3.Connection, vector: Sequence[float], limit: int) -> list[Chunk]:
    """Return the chunks whose vectors are closest to `vector`, closest first."""
    rows = conn.execute(
        f"""
        SELECT {CHUNK_AND_ITEM}
        JOIN chunk_vectors ON chunk_vectors.chunk_id = chunks.id
        WHERE chunk_vectors.embedding MATCH ? AND k = ?
        ORDER BY chunk_vectors.distance
        """,
        (sqlite_vec.serialize_float32(list(vector)), limit),
    )
    return [to_chunk(row) for row in rows]


def created_since(conn: sqlite3.Connection, since: datetime) -> list[Chunk]:
    """Return chunks made at or after `since`, oldest first."""
    rows = conn.execute(
        f"SELECT {CHUNK_AND_ITEM} WHERE chunks.created_at >= ? ORDER BY chunks.created_at",
        (_utc(since),),
    )
    return [to_chunk(row) for row in rows]


def to_chunk(row: sqlite3.Row) -> Chunk:
    """Build a Chunk, with its item, from a row selected with CHUNK_AND_ITEM."""
    return Chunk(
        id=row["chunk_id"],
        item=to_item(row),
        title=row["title"],
        gist=row["gist"],
        goal=row["goal"],
        why=row["why"],
        question=row["question"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()
