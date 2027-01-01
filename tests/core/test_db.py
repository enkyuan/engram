import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from engram.core import db
from engram.core.models import Hit, Item, Scope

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
    assert db.search(conn, "cramming") == [Hit(item, "Spaced repetition beats cramming.")]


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
    assert [hit.item.text for hit in db.search(conn, "second")] == ["second draft"]
    kept = conn.execute("SELECT text FROM item_versions").fetchall()
    assert [row["text"] for row in kept] == ["first draft"]


def test_search_takes_any_word_and_puts_the_item_with_more_of_them_first(
    conn: sqlite3.Connection,
) -> None:
    db.upsert_items(
        conn,
        [
            capture("FSRS is an algorithm", url="https://example.com/1"),
            capture("FSRS schedules reviews", url="https://example.com/2"),
            capture("Salt the pasta water", url="https://example.com/3"),
        ],
    )

    found = db.search(conn, "fsrs reviews")

    assert [hit.item.text for hit in found] == ["FSRS schedules reviews", "FSRS is an algorithm"]


def test_search_ignores_words_too_common_to_tell_items_apart(conn: sqlite3.Connection) -> None:
    db.upsert_items(
        conn,
        [
            capture("FSRS schedules the reviews", url="https://example.com/1"),
            capture("Salt the pasta water", url="https://example.com/2"),
        ],
    )

    assert [hit.item.text for hit in db.search(conn, "The reviews")] == [
        "FSRS schedules the reviews"
    ]
    assert len(db.search(conn, "the")) == 2


def test_search_matches_other_forms_of_a_word(conn: sqlite3.Connection) -> None:
    db.upsert_items(conn, [capture("FSRS schedules reviews")])

    assert len(db.search(conn, "reviewing schedule")) == 1


@pytest.mark.parametrize("query", ["", "   ", "-", 'c++ "quoted" AND -', "NEAR(", "*", "OR"])
def test_search_reads_punctuation_and_query_syntax_as_plain_text(
    conn: sqlite3.Connection, query: str
) -> None:
    db.upsert_items(conn, [capture("FSRS schedules reviews")])

    assert db.search(conn, query) == []


def test_search_shows_the_passage_that_matched(conn: sqlite3.Connection) -> None:
    filler = "Nothing to see in this sentence. " * 40
    db.upsert_items(conn, [capture(f"{filler}Spacing beats\ncramming. {filler}")])

    [hit] = db.search(conn, "cramming")

    assert "Spacing beats cramming." in hit.excerpt
    assert len(hit.excerpt) < len(hit.item.text) / 2


def test_search_can_be_narrowed_to_a_source_and_to_recent_items(conn: sqlite3.Connection) -> None:
    old = Item.capture(
        source="craft", text="FSRS notes", captured_at=NOW - timedelta(days=30), method="api"
    )
    new = capture("FSRS schedules reviews")
    db.upsert_items(conn, [old, new])

    assert [hit.item for hit in db.search(conn, "fsrs", scope=Scope(source="craft"))] == [old]
    recent = Scope(since=NOW - timedelta(days=7))
    assert [hit.item for hit in db.search(conn, "fsrs", scope=recent)] == [new]


def test_an_index_made_before_stemming_is_rebuilt(tmp_path: Path) -> None:
    path = tmp_path / "engram.db"
    with closing(db.connect(path)) as conn:
        db.upsert_items(conn, [capture("FSRS schedules reviews")])
        conn.executescript(
            "DROP TABLE items_fts;"
            "CREATE VIRTUAL TABLE items_fts"
            " USING fts5 (text, content = 'items', content_rowid = 'pk');"
            "INSERT INTO items_fts (items_fts) VALUES ('rebuild');"
        )
        assert db.search(conn, "reviewing") == []

    with closing(db.connect(path)) as conn:
        assert len(db.search(conn, "reviewing")) == 1
        db.upsert_items(conn, [capture("Cramming fades", url="https://example.com/2")])
        assert len(db.search(conn, "fade")) == 1


def test_an_index_upgrade_that_fails_leaves_the_old_index_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "engram.db"
    with closing(db.connect(path)) as conn:
        db.upsert_items(conn, [capture("Reviewing notes")])
        conn.executescript(
            "DROP TABLE items_fts;"
            "CREATE VIRTUAL TABLE items_fts"
            " USING fts5 (text, content = 'items', content_rowid = 'pk');"
            "INSERT INTO items_fts (items_fts) VALUES ('rebuild');"
        )
    schema = db.resources.files("engram.core").joinpath("schema.sql").read_text()

    class CutShort:
        def joinpath(self, name: str) -> "CutShort":
            return self

        def read_text(self) -> str:
            return schema + "SELECT * FROM a_table_that_is_not_there;"

    with monkeypatch.context() as patch:
        patch.setattr(db.resources, "files", lambda package: CutShort())
        with pytest.raises(sqlite3.OperationalError):
            db.connect(path)

    with closing(sqlite3.connect(path)) as raw:
        assert raw.execute("SELECT count(*) FROM items_fts('reviewing')").fetchone() == (1,)
    with closing(db.connect(path)) as conn:
        assert len(db.search(conn, "review")) == 1


def test_reopening_the_database_keeps_its_contents(tmp_path: Path) -> None:
    path = tmp_path / "engram.db"
    with closing(db.connect(path)) as first:
        db.upsert_items(first, [capture("persisted")])
    with closing(db.connect(path)) as second:
        assert len(db.search(second, "persisted")) == 1


def test_pond_items_stored_under_their_text_are_removed_once(tmp_path: Path) -> None:
    """Before Pond's own id identified a save with no URL, its text did."""
    path = tmp_path / "engram.db"
    note = Item.capture(source="pond", text="An old note.", captured_at=NOW, method="folder")
    linked = capture("A bookmark.")
    call = Item.capture(source="calls", text="A transcript.", captured_at=NOW, method="whisper")
    with closing(db.connect(path)) as conn:
        db.upsert_items(conn, [note, linked, call])
        db.upsert_items(conn, [replace(note, text="An old note, edited.", content_hash="new")])
        conn.execute(
            "INSERT INTO chunks (id, item_id, title, gist, created_at) VALUES ('c', ?, '', '', '')",
            (note.id,),
        )
        conn.execute("INSERT INTO chunked_items VALUES (?, ?)", (note.id, note.content_hash))
        conn.execute("INSERT INTO cards VALUES ('c', '', '')")
        conn.execute("INSERT INTO reviews VALUES ('c', '', '')")
        conn.execute("PRAGMA user_version = 0")
        conn.commit()

    with closing(db.connect(path)) as conn:
        assert [row["id"] for row in conn.execute("SELECT id FROM items ORDER BY id")] == sorted(
            [linked.id, call.id]
        )
        for table in ("chunks", "chunked_items", "cards", "reviews", "item_versions"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
        assert db.search(conn, "note") == []
        kept = Item.capture(source="pond", key="01J", text="A note.", captured_at=NOW, method="x")
        db.upsert_items(conn, [kept])

    with closing(db.connect(path)) as conn:
        assert len(db.search(conn, "note")) == 1
