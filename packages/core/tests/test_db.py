import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from engram_core import db
from engram_core.models import Item

NOW = datetime(2027, 1, 1, tzinfo=UTC)
URL = "https://example.com/spacing"


def capture(text: str, url: str = URL) -> Item:
    return Item.capture(source="pond", url=url, text=text, captured_at=NOW, method="folder")


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with closing(db.connect(tmp_path / "nested" / "engram.db")) as connection:
        yield connection


def test_item_round_trips_through_the_store(conn: sqlite3.Connection) -> None:
    item = capture("Spaced repetition beats cramming.")
    db.upsert_items(conn, [item])
    assert db.search(conn, "cramming") == [item]


def test_rerunning_a_sync_changes_nothing(conn: sqlite3.Connection) -> None:
    item = capture("Spaced repetition beats cramming.")
    assert db.upsert_items(conn, [item]) == 1
    assert db.upsert_items(conn, [item]) == 0
    assert conn.execute("SELECT count(*) FROM items").fetchone()[0] == 1


def test_changed_content_replaces_the_item_and_keeps_the_old_version(
    conn: sqlite3.Connection,
) -> None:
    db.upsert_items(conn, [capture("first draft")])
    assert db.upsert_items(conn, [capture("second draft")]) == 1

    assert db.search(conn, "first") == []
    assert [item.text for item in db.search(conn, "second")] == ["second draft"]
    kept = conn.execute("SELECT text FROM item_versions").fetchall()
    assert [row["text"] for row in kept] == ["first draft"]


def test_search_needs_every_word_and_treats_punctuation_as_text(
    conn: sqlite3.Connection,
) -> None:
    db.upsert_items(
        conn,
        [
            capture("FSRS schedules reviews", url="https://example.com/1"),
            capture("FSRS is an algorithm", url="https://example.com/2"),
        ],
    )
    assert len(db.search(conn, "fsrs")) == 2
    assert len(db.search(conn, "fsrs reviews")) == 1
    assert db.search(conn, 'c++ "quoted" AND -') == []


def test_reopening_the_database_keeps_its_contents(tmp_path: Path) -> None:
    path = tmp_path / "engram.db"
    with closing(db.connect(path)) as first:
        db.upsert_items(first, [capture("persisted")])
    with closing(db.connect(path)) as second:
        assert len(db.search(second, "persisted")) == 1
