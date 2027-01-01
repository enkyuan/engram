"""Storing review state. The scheduler's own data is kept as opaque JSON."""

import sqlite3
from datetime import UTC, datetime

from engram.core.chunks import to_chunk
from engram.core.errors import ChunkGoneError
from engram.core.models import Chunk


def due(conn: sqlite3.Connection, now: datetime) -> list[Chunk]:
    """Return chunks with a question that are due for review, never-reviewed ones first."""
    rows = conn.execute(
        """
        SELECT chunk_items.* FROM chunk_items
        LEFT JOIN cards ON cards.chunk_id = chunk_items.chunk_id
        WHERE chunk_items.question IS NOT NULL AND (cards.due IS NULL OR cards.due <= ?)
        ORDER BY cards.due, chunk_items.created_at
        """,
        (_utc(now),),
    )
    return [to_chunk(row) for row in rows]


def state(conn: sqlite3.Connection, chunk_id: str) -> str | None:
    """Return the scheduler's stored state for a chunk, or None if it was never reviewed."""
    row = conn.execute("SELECT state FROM cards WHERE chunk_id = ?", (chunk_id,)).fetchone()
    return row["state"] if row else None


def record(
    conn: sqlite3.Connection,
    chunk_id: str,
    *,
    state: str,
    due: datetime,
    reviewed_at: datetime,
    log: str,
) -> None:
    """Store a chunk's new review state and keep the log of the review that produced it.

    Raises ChunkGoneError, storing nothing, when the chunk no longer exists.
    """
    try:
        with conn:
            conn.execute(
                "INSERT INTO cards (chunk_id, due, state) VALUES (?, ?, ?)"
                " ON CONFLICT (chunk_id) DO UPDATE SET due = excluded.due, state = excluded.state",
                (chunk_id, _utc(due), state),
            )
            conn.execute(
                "INSERT INTO reviews (chunk_id, reviewed_at, log) VALUES (?, ?, ?)",
                (chunk_id, _utc(reviewed_at), log),
            )
    except sqlite3.IntegrityError as error:  # the only constraint here is that the chunk exists
        raise ChunkGoneError(chunk_id) from error


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()
