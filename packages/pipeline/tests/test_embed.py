import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from engram_core import chunks, db
from engram_core.models import Chunk, Item
from engram_pipeline import embed

NOW = datetime(2027, 1, 1, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "engram.db")
    item = Item.capture(source="test", url=None, text="notes", captured_at=NOW, method="test")
    db.upsert_items(connection, [item])
    chunks.save_chunks(
        connection,
        item,
        [
            Chunk("m", item, "Memory fades on a curve", "Gist.", None, None, NOW),
            Chunk("c", item, "Cooking rests on salt", "Gist.", None, None, NOW),
        ],
    )
    yield connection
    connection.close()


def test_every_chunk_gets_a_vector_once(conn: sqlite3.Connection, embedder) -> None:
    assert embed.embed_new(conn, embedder) == 2
    assert embed.embed_new(conn, embedder) == 0
    assert embedder.encoded == ["Memory fades on a curve\nGist.", "Cooking rests on salt\nGist."]


def test_search_finds_the_chunk_closest_in_meaning(conn: sqlite3.Connection, embedder) -> None:
    embed.embed_new(conn, embedder)

    found = embed.search(conn, "how does memory work?", embedder, limit=1)

    assert [chunk.id for chunk in found] == ["m"]


def test_an_empty_query_finds_nothing(conn: sqlite3.Connection, embedder) -> None:
    assert embed.search(conn, "  ", embedder, limit=5) == []


def test_vectors_that_point_the_same_way_are_alike() -> None:
    assert embed.cosine([1.0, 0.0], [3.0, 0.0]) == pytest.approx(1.0)
    assert embed.cosine([1.0, 0.0], [0.0, 2.0]) == 0.0
    assert embed.cosine([0.0, 0.0], [1.0, 0.0]) == 0.0
