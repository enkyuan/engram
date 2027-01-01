import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from engram.core import cards, chunks, db
from engram.core.errors import ChunkGoneError
from engram.core.models import Chunk, Item
from engram.pipeline import review

NOW = datetime(2027, 1, 1, 9, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "engram.db")
    yield connection
    connection.close()


@pytest.fixture
def chunk(conn: sqlite3.Connection) -> Chunk:
    item = Item.capture(source="test", url=None, text="notes", captured_at=NOW, method="test")
    db.upsert_items(conn, [item])
    made = Chunk("c1", item, "A claim", "Gist.", None, "What is claimed?", NOW)
    chunks.save_chunks(conn, item, [made])
    return made


def test_a_graded_chunk_leaves_the_queue_until_it_is_due(
    conn: sqlite3.Connection, chunk: Chunk
) -> None:
    assert cards.due(conn, NOW) == [chunk]

    due = review.grade(conn, chunk, remembered=True, now=NOW)

    assert due > NOW
    assert cards.due(conn, NOW) == []
    assert cards.due(conn, due) == [chunk]


def test_remembering_pushes_the_next_review_further_out_than_forgetting(
    conn: sqlite3.Connection, chunk: Chunk
) -> None:
    moment, remembered_gaps = NOW, []
    for _ in range(4):
        due = review.grade(conn, chunk, remembered=True, now=moment)
        remembered_gaps.append(due - moment)
        moment = due
    assert remembered_gaps[-1] > timedelta(days=1)

    due = review.grade(conn, chunk, remembered=False, now=moment)

    assert due - moment < remembered_gaps[-1]


def test_every_review_is_logged(conn: sqlite3.Connection, chunk: Chunk) -> None:
    review.grade(conn, chunk, remembered=True, now=NOW)
    review.grade(conn, chunk, remembered=False, now=NOW + timedelta(days=1))

    assert conn.execute("SELECT count(*) FROM reviews").fetchone()[0] == 2


def test_a_review_of_a_chunk_dropped_while_its_question_was_open_is_not_recorded(
    conn: sqlite3.Connection, chunk: Chunk
) -> None:
    edited = Item.capture(
        source="test", url="https://example.com/a", text="old", captured_at=NOW, method="test"
    )
    db.upsert_items(conn, [edited])
    asked = Chunk("c2", edited, "A claim", "Gist.", None, "What is claimed?", NOW)
    chunks.save_chunks(conn, edited, [asked])
    db.upsert_items(
        conn,
        [Item.capture(source="test", url=edited.url, text="new", captured_at=NOW, method="test")],
    )

    with pytest.raises(ChunkGoneError):
        review.grade(conn, asked, remembered=True, now=NOW)

    assert cards.state(conn, "c2") is None
