import sqlite3
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from engram_core import chunks, db
from engram_core.models import Chunk, Item
from engram_pipeline import embed

NOW = datetime(2027, 1, 1, tzinfo=UTC)


class ByKeyword:
    """Stands in for the model: a text points along the axis of the keyword it mentions."""

    AXES = ("memory", "cooking")

    def __init__(self) -> None:
        self.embedded: list[str] = []

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedded += texts
        return [self.query(text) for text in texts]

    def query(self, text: str) -> list[float]:
        leading = [1.0 if axis in text.lower() else 0.0 for axis in self.AXES]
        return [*leading, *[0.0] * (384 - len(leading))]


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "engram.db")
    item = Item.capture(source="test", url=None, text="notes", captured_at=NOW, method="test")
    db.upsert_items(connection, [item])
    chunks.save_chunks(
        connection,
        item,
        [
            Chunk("m", item, "Memory fades on a curve", "Gist.", None, None, None, NOW),
            Chunk("c", item, "Cooking rests on salt", "Gist.", None, None, None, NOW),
        ],
    )
    yield connection
    connection.close()


def test_every_chunk_gets_a_vector_once(conn: sqlite3.Connection) -> None:
    embedder = ByKeyword()

    assert embed.embed_new(conn, embedder) == 2
    assert embed.embed_new(conn, embedder) == 0
    assert embedder.embedded == ["Memory fades on a curve\nGist.", "Cooking rests on salt\nGist."]


def test_search_finds_the_chunk_closest_in_meaning(conn: sqlite3.Connection) -> None:
    embedder = ByKeyword()
    embed.embed_new(conn, embedder)

    found = embed.search(conn, "how does memory work?", embedder, limit=1)

    assert [chunk.id for chunk in found] == ["m"]


def test_an_empty_query_finds_nothing(conn: sqlite3.Connection) -> None:
    assert embed.search(conn, "  ", ByKeyword(), limit=5) == []
