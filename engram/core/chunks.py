"""Storing chunks and their vectors, and finding chunks again."""

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

import sqlite_vec

from engram.core.db import scope_params, to_item
from engram.core.models import EVERYTHING, Chunk, Item, Scope


def unchunked_items(conn: sqlite3.Connection, min_chars: int) -> list[Item]:
    """Return items not cut since their content last changed, at least `min_chars` long."""
    rows = conn.execute(
        """
        SELECT items.* FROM items
        LEFT JOIN chunked_items ON chunked_items.item_id = items.id
        WHERE chunked_items.item_id IS NULL AND length(items.text) >= ?
        ORDER BY items.captured_at
        """,
        (min_chars,),
    )
    return [to_item(row) for row in rows]


def save_chunks(conn: sqlite3.Connection, item: Item, chunks: Sequence[Chunk]) -> bool:
    """Store an item's chunks and mark the item as done, even when it yielded none.

    Nothing is stored, and False is returned, when the item's content has changed since
    `item` was read or another sync has already cut it: the chunks would be stale or doubled.
    """
    with conn:
        # Taking the write lock first means no other sync can change the item mid-save.
        conn.execute("BEGIN IMMEDIATE")
        waiting = conn.execute(
            """
            SELECT 1 FROM items
            LEFT JOIN chunked_items ON chunked_items.item_id = items.id
            WHERE items.id = ? AND items.content_hash = ? AND chunked_items.item_id IS NULL
            """,
            (item.id, item.content_hash),
        ).fetchone()
        if waiting is None:
            return False
        conn.executemany(
            "INSERT INTO chunks (id, item_id, title, gist, goal, question, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (c.id, item.id, c.title, c.gist, c.goal, c.question, _utc(c.created_at))
                for c in chunks
            ],
        )
        conn.execute(
            "INSERT INTO chunked_items (item_id, content_hash) VALUES (?, ?)",
            (item.id, item.content_hash),
        )
    return True


def unembedded(conn: sqlite3.Connection) -> list[Chunk]:
    """Return chunks that have no vector yet."""
    rows = conn.execute(
        "SELECT * FROM chunk_items WHERE chunk_id NOT IN (SELECT chunk_id FROM chunk_vectors)"
    )
    return [to_chunk(row) for row in rows]


def save_vectors(conn: sqlite3.Connection, vectors: Iterable[tuple[str, Sequence[float]]]) -> None:
    """Store one vector per chunk id, leaving out chunks dropped since they were read."""
    with conn:
        conn.executemany(
            "INSERT INTO chunk_vectors (chunk_id, embedding)"
            " SELECT :id, :vector WHERE EXISTS (SELECT 1 FROM chunks WHERE id = :id)",
            [
                {"id": chunk_id, "vector": sqlite_vec.serialize_float32(list(vector))}
                for chunk_id, vector in vectors
            ],
        )


def nearest(
    conn: sqlite3.Connection,
    vector: Sequence[float],
    limit: int,
    scope: Scope = EVERYTHING,
    min_likeness: float = -1.0,
) -> list[Chunk]:
    """Return each item's chunk that points most like `vector`, closest first.

    Only chunks in `scope` count, and an item appears once, so `limit` is a number of items.
    `min_likeness` is a cosine, from -1 to 1: chunks less like `vector` than that are left out.
    """
    # With a lone min(), SQLite takes the other columns from the row that holds the minimum.
    rows = conn.execute(
        """
        SELECT chunk_items.*,
               min(vec_distance_cosine(chunk_vectors.embedding, :vector)) AS distance
        FROM chunk_items
        JOIN chunk_vectors ON chunk_vectors.chunk_id = chunk_items.chunk_id
        WHERE vec_distance_cosine(chunk_vectors.embedding, :vector) <= 1 - :min_likeness
          AND (:source IS NULL OR chunk_items.source = :source)
          AND (:since IS NULL OR chunk_items.captured_at >= :since)
          AND (:goal IS NULL OR chunk_items.goal = :goal)
        GROUP BY chunk_items.id
        ORDER BY distance
        LIMIT :limit
        """,
        scope_params(scope)
        | {
            "vector": sqlite_vec.serialize_float32(list(vector)),
            "min_likeness": min_likeness,
            "limit": limit,
        },
    )
    return [to_chunk(row) for row in rows]


def created_since(conn: sqlite3.Connection, since: datetime) -> list[Chunk]:
    """Return chunks made at or after `since`, oldest first."""
    rows = conn.execute(
        "SELECT * FROM chunk_items WHERE created_at >= ? ORDER BY created_at", (_utc(since),)
    )
    return [to_chunk(row) for row in rows]


def to_chunk(row: sqlite3.Row) -> Chunk:
    """Build a Chunk, with its item, from a row of the chunk_items view."""
    return Chunk(
        id=row["chunk_id"],
        item=to_item(row),
        title=row["title"],
        gist=row["gist"],
        goal=row["goal"],
        question=row["question"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()
