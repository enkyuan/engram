import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from engram.core import cards, chunks, db
from engram.core.models import Chunk, Item, Scope

NOW = datetime(2027, 1, 1, 12, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "engram.db")
    yield connection
    connection.close()


def an_item(
    text: str = "Spacing reviews out beats cramming them together.", url: str | None = None
) -> Item:
    return Item.capture(
        source="test",
        url=url or f"https://example.com/{len(text)}",
        text=text,
        captured_at=NOW,
        method="t",
    )


def a_chunk(
    item: Item, chunk_id: str = "c1", question: str | None = "What beats cramming?"
) -> Chunk:
    return Chunk(
        id=chunk_id,
        item=item,
        title="Spaced reviews beat cramming",
        gist="Reviews spread over days are remembered longer.",
        goal="Learn faster",
        question=question,
        created_at=NOW,
    )


def vector(*leading: float) -> list[float]:
    return [*leading, *[0.0] * (256 - len(leading))]


def test_an_item_waits_to_be_cut_until_its_chunks_are_saved(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    assert chunks.unchunked_items(conn, 10) == [item]

    chunks.save_chunks(conn, item, [a_chunk(item)])

    assert chunks.unchunked_items(conn, 10) == []


def test_an_item_that_yields_no_chunks_is_not_cut_again(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])

    chunks.save_chunks(conn, item, [])

    assert chunks.unchunked_items(conn, 10) == []


def test_an_edited_item_loses_its_chunks_and_waits_to_be_cut_again(
    conn: sqlite3.Connection,
) -> None:
    item = an_item(url="https://example.com/note")
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item)])
    chunks.save_vectors(conn, [("c1", vector(1.0))])
    cards.record(conn, "c1", state="{}", due=NOW, reviewed_at=NOW, log="{}")

    edited = an_item("Spacing reviews out beats rereading.", url="https://example.com/note")
    db.upsert_items(conn, [edited])

    assert chunks.unchunked_items(conn, 10) == [edited]
    assert chunks.created_since(conn, NOW - timedelta(days=1)) == []
    assert chunks.nearest(conn, vector(1.0), limit=5) == []
    assert cards.state(conn, "c1") is None
    assert conn.execute("SELECT count(*) FROM reviews").fetchone()[0] == 0


def test_syncing_an_unchanged_item_again_keeps_its_chunks(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item)])

    db.upsert_items(conn, [item])

    assert chunks.unchunked_items(conn, 10) == []
    assert chunks.created_since(conn, NOW - timedelta(days=1)) == [a_chunk(item)]


def test_rewriting_an_item_with_the_same_content_keeps_its_chunks(
    conn: sqlite3.Connection,
) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item)])

    with conn:
        conn.execute("UPDATE items SET content_hash = content_hash")

    assert chunks.created_since(conn, NOW - timedelta(days=1)) == [a_chunk(item)]


def test_a_cut_of_content_the_item_no_longer_has_is_not_saved(conn: sqlite3.Connection) -> None:
    item = an_item(url="https://example.com/note")
    db.upsert_items(conn, [item])
    edited = an_item("Spacing reviews out beats rereading.", url="https://example.com/note")
    db.upsert_items(conn, [edited])

    assert not chunks.save_chunks(conn, item, [a_chunk(item)])

    assert chunks.created_since(conn, NOW - timedelta(days=1)) == []
    assert chunks.unchunked_items(conn, 10) == [edited]


def test_an_item_another_sync_already_cut_is_not_cut_twice(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])

    assert chunks.save_chunks(conn, item, [a_chunk(item)])
    assert not chunks.save_chunks(conn, item, [a_chunk(item)])

    assert chunks.created_since(conn, NOW - timedelta(days=1)) == [a_chunk(item)]


def test_a_vector_for_a_chunk_that_is_gone_is_not_saved(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item)])

    chunks.save_vectors(conn, [("c1", vector(1.0)), ("gone", vector(1.0))])

    stored = [row[0] for row in conn.execute("SELECT chunk_id FROM chunk_vectors")]
    assert stored == ["c1"]


def test_items_with_too_little_text_are_never_offered(conn: sqlite3.Connection) -> None:
    db.upsert_items(conn, [an_item("A tab title")])

    assert chunks.unchunked_items(conn, 20) == []


def test_a_chunk_comes_back_with_its_item(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item)])

    assert chunks.created_since(conn, NOW - timedelta(days=1)) == [a_chunk(item)]
    assert chunks.created_since(conn, NOW + timedelta(days=1)) == []


def test_chunks_wait_for_a_vector_until_one_is_saved(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item)])
    assert chunks.unembedded(conn) == [a_chunk(item)]

    chunks.save_vectors(conn, [("c1", vector(1.0))])

    assert chunks.unembedded(conn) == []


def test_nearest_returns_the_closest_chunks_first(conn: sqlite3.Connection) -> None:
    for dots, name in enumerate(("near", "far", "mid")):
        item = an_item(f"A note called {name}" + "." * (dots * 2))
        db.upsert_items(conn, [item])
        chunks.save_chunks(conn, item, [a_chunk(item, name)])
    chunks.save_vectors(
        conn, [("near", vector(1.0)), ("far", vector(0.0, 1.0)), ("mid", vector(0.8, 0.6))]
    )

    found = chunks.nearest(conn, vector(1.0), limit=2)

    assert [chunk.id for chunk in found] == ["near", "mid"]
    assert [chunk.id for chunk in chunks.nearest(conn, vector(1.0), 3, min_likeness=0.9)] == [
        "near"
    ]


def test_nearest_counts_an_item_once_by_its_closest_chunk(conn: sqlite3.Connection) -> None:
    long, short = an_item("A long note, cut into three chunks."), an_item("A short note.")
    db.upsert_items(conn, [long, short])
    chunks.save_chunks(conn, long, [a_chunk(long, name) for name in ("l1", "l2", "l3")])
    chunks.save_chunks(conn, short, [a_chunk(short, "s1")])
    chunks.save_vectors(
        conn,
        [
            ("l1", vector(0.8, 0.6)),
            ("l2", vector(1.0)),
            ("l3", vector(0.9, 0.436)),
            ("s1", vector(0.6, 0.8)),
        ],
    )

    found = chunks.nearest(conn, vector(1.0), limit=2)

    assert [chunk.id for chunk in found] == ["l2", "s1"]


def test_nearest_can_be_narrowed_to_a_goal_a_source_and_recent_items(
    conn: sqlite3.Connection,
) -> None:
    item, other = an_item(), an_item("Another note, which serves no goal.")
    db.upsert_items(conn, [item, other])
    chunks.save_chunks(conn, item, [a_chunk(item, "aimed")])
    chunks.save_chunks(conn, other, [Chunk("aimless", other, "A title", "A gist", None, None, NOW)])
    chunks.save_vectors(conn, [("aimed", vector(0.6, 0.8)), ("aimless", vector(1.0))])

    def found(scope: Scope) -> list[str]:
        return [chunk.id for chunk in chunks.nearest(conn, vector(1.0), 5, scope)]

    assert found(Scope(goal="Learn faster")) == ["aimed"]
    assert found(Scope(source="test")) == ["aimless", "aimed"]
    assert found(Scope(source="elsewhere")) == []
    assert found(Scope(since=NOW + timedelta(days=1))) == []


def test_only_chunks_with_a_question_come_up_for_review(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item, "asks"), a_chunk(item, "silent", question=None)])

    assert [chunk.id for chunk in cards.due(conn, NOW)] == ["asks"]


def test_a_reviewed_chunk_is_not_due_again_until_its_date(conn: sqlite3.Connection) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    chunks.save_chunks(conn, item, [a_chunk(item)])
    assert cards.state(conn, "c1") is None

    tomorrow = NOW + timedelta(days=1)
    cards.record(conn, "c1", state="{}", due=tomorrow, reviewed_at=NOW, log="{}")

    assert cards.state(conn, "c1") == "{}"
    assert cards.due(conn, NOW) == []
    assert [chunk.id for chunk in cards.due(conn, tomorrow)] == ["c1"]
