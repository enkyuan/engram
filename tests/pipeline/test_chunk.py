import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from engram.core import chunks, db
from engram.core.errors import NotConfiguredError
from engram.core.models import Chunk, Item
from engram.pipeline import chunk

SPACING = (
    "# Notes on studying\n\n"
    "Spaced reviews beat cramming for memory. "
    "I read this on a long train ride last autumn. "
    "Reviews fight forgetting when they are spread over days. "
    "Cramming only feels like it builds memory."
)
COOKING = "Salt early, and cooking gets easier. " + "Most kitchens are too warm in the summer. " * 3


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "engram.db")
    yield connection
    connection.close()


@pytest.fixture
def goals(tmp_path: Path) -> Path:
    path = tmp_path / "goals.md"
    path.write_text("# Goals\n\n- Learn with spaced reviews and less cramming\n", encoding="utf-8")
    return path


def saved(conn: sqlite3.Connection, text: str, name: str = "a") -> Item:
    item = Item.capture(
        source="test",
        url=f"https://example.com/{name}",
        text=text,
        captured_at=datetime(2027, 1, 1, tzinfo=UTC),
        method="test",
    )
    db.upsert_items(conn, [item])
    return item


def all_chunks(conn: sqlite3.Connection) -> list[Chunk]:
    return chunks.created_since(conn, datetime(2000, 1, 1, tzinfo=UTC))


def test_a_chunk_is_titled_by_its_opening_sentence(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    item = saved(conn, SPACING)

    assert chunk.chunk_new(conn, goals, embedder) == 1

    [made] = all_chunks(conn)
    assert made.item == item
    assert made.title == "Spaced reviews beat cramming for memory."  # not the heading above it


def test_the_gist_keeps_the_other_sentences_that_say_the_most(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    saved(conn, SPACING)

    chunk.chunk_new(conn, goals, embedder)

    [made] = all_chunks(conn)
    assert made.gist == (
        "Reviews fight forgetting when they are spread over days. "
        "Cramming only feels like it builds memory."
    )


def test_a_chunk_that_serves_a_goal_gets_a_question_with_its_key_word_blanked(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    saved(conn, "Cramming is a poor way to study for an exam. " + "Spaced study works. " * 4)

    chunk.chunk_new(conn, goals, embedder)

    [made] = all_chunks(conn)
    assert made.goal == "Learn with spaced reviews and less cramming"
    assert made.question == "_____ is a poor way to study for an exam."


def test_a_chunk_that_serves_no_goal_has_no_question(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    saved(conn, COOKING)

    chunk.chunk_new(conn, goals, embedder)

    [made] = all_chunks(conn)
    assert made.title == "Salt early, and cooking gets easier."
    assert made.goal is None
    assert made.question is None


def test_a_long_item_is_cut_where_its_structure_breaks(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    study = "Spaced reviews beat cramming every single time. " * 15
    kitchen = "Salt early, and cooking gets easier for everyone. " * 15
    saved(conn, f"{study}\n\n{kitchen}")

    assert chunk.chunk_new(conn, goals, embedder) == 2

    first, second = all_chunks(conn)
    assert (first.goal, second.goal) == ("Learn with spaced reviews and less cramming", None)
    assert first.id != second.id


def test_an_unchanged_item_is_cut_once(conn: sqlite3.Connection, goals: Path, embedder) -> None:
    saved(conn, SPACING)

    assert chunk.chunk_new(conn, goals, embedder) == 1
    assert chunk.chunk_new(conn, goals, embedder) == 0


def test_an_edited_item_is_cut_again_and_its_old_chunks_are_gone(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    saved(conn, SPACING)
    chunk.chunk_new(conn, goals, embedder)

    saved(conn, f"Rereading notes feels productive but is soon forgotten. {SPACING}")

    assert chunk.chunk_new(conn, goals, embedder) == 1
    assert [made.title for made in all_chunks(conn)] == [
        "Rereading notes feels productive but is soon forgotten."
    ]


def test_an_item_with_too_little_text_is_left_alone(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    saved(conn, "A tab title")

    assert chunk.chunk_new(conn, goals, embedder) == 0
    assert embedder.encoded == []


def test_text_with_no_full_sentence_is_kept_whole(
    conn: sqlite3.Connection, goals: Path, embedder
) -> None:
    saved(conn, "\n".join(["- spaced reviews", "- less cramming", "- more sleep"] * 4))

    chunk.chunk_new(conn, goals, embedder)

    [made] = all_chunks(conn)
    assert made.title.startswith("- spaced reviews - less cramming - more sleep")
    assert made.gist == ""


@pytest.mark.parametrize("content", [None, "", "\n# \n- \n"])
def test_nothing_is_cut_until_goals_are_written(
    conn: sqlite3.Connection, tmp_path: Path, embedder, content: str | None
) -> None:
    saved(conn, SPACING)
    goals = tmp_path / "goals.md"
    if content is not None:
        goals.write_text(content, encoding="utf-8")

    with pytest.raises(NotConfiguredError, match=r"write your goals in .*goals\.md"):
        chunk.chunk_new(conn, goals, embedder)
    assert embedder.encoded == []
    assert all_chunks(conn) == []
