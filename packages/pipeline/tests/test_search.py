import sqlite3
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from engram_core import chunks, db
from engram_core.errors import NotConfiguredError
from engram_core.models import Chunk, Item, Scope
from engram_pipeline import embed
from engram_pipeline.search import RERANK_POOL, search

NOW = datetime(2027, 1, 1, tzinfo=UTC)


def an_item(name: str, text: str, source: str = "test") -> Item:
    return Item.capture(
        source=source, url=f"https://example.com/{name}", text=text, captured_at=NOW, method="t"
    )


# Found by word alone, by meaning alone, and both ways. The stand-in model knows
# "forgetting" and "memory" as unrelated words, so only a chunk's title ties them.
WORDS = an_item("words", "Ebbinghaus drew the forgetting curve in 1885.", source="pond")
MEANING = an_item("meaning", "What we learn fades unless we go back to it.")
BOTH = an_item("both", "The forgetting curve is steepest in the first day.")
COOKING = an_item("cooking", "Salt the water before the pasta goes in.")


@pytest.fixture
def conn(tmp_path: Path, embedder) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "engram.db")
    db.upsert_items(connection, [WORDS, MEANING, BOTH, COOKING])
    for item, title in [
        (MEANING, "Forgetting is fast"),
        (BOTH, "Forgetting is fastest at first"),
        (COOKING, "Cooking rests on salt"),
    ]:
        chunk = Chunk(item.id, item, title, "Gist.", "Learn faster", None, NOW)
        chunks.save_chunks(connection, item, [chunk])
    embed.embed_new(connection, embedder)
    yield connection
    connection.close()


class Unloadable:
    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotConfiguredError("no network")

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        raise NotConfiguredError("no network")


class LastFirst:
    """Stands in for the reranker: it likes each passage more than the one before."""

    def __init__(self) -> None:
        self.read: list[str] = []

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        self.read += passages
        return [float(place) for place in range(1, len(passages) + 1)]


class OnlyCurves:
    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [1.0 if "curve" in passage else 0.0 for passage in passages]


def names(found) -> list[str]:
    return [hit.item.url.rsplit("/", 1)[1] for hit in found.hits]


def test_search_merges_word_and_meaning_and_puts_items_found_both_ways_first(
    conn: sqlite3.Connection, embedder
) -> None:
    found = search(conn, "the forgetting curve", embedder=embedder)

    assert names(found) == ["both", "words", "meaning"]
    assert found.skipped == []


def test_a_hit_shows_the_words_that_matched_or_else_the_chunk(
    conn: sqlite3.Connection, embedder
) -> None:
    found = search(conn, "the forgetting curve", embedder=embedder)

    assert [hit.excerpt for hit in found.hits] == [
        "The forgetting curve is steepest in the first day.",
        "Ebbinghaus drew the forgetting curve in 1885.",
        "Forgetting is fast Gist.",
    ]


def test_chunks_that_mean_something_else_are_left_out(conn: sqlite3.Connection, embedder) -> None:
    assert names(search(conn, "salt", embedder=embedder)) == ["cooking"]
    assert names(search(conn, "kubernetes", embedder=embedder)) == []
    assert names(search(conn, "   ", embedder=embedder)) == []


def test_an_item_found_through_several_chunks_is_listed_once(
    conn: sqlite3.Connection, embedder
) -> None:
    second = Chunk("second", MEANING, "Forgetting slows later", "Gist.", None, None, NOW)
    conn.execute(
        "INSERT INTO chunks (id, item_id, title, gist, created_at) VALUES (?, ?, ?, ?, ?)",
        (second.id, MEANING.id, second.title, second.gist, NOW.isoformat()),
    )
    embed.embed_new(conn, embedder)

    assert names(search(conn, "forgetting", embedder=embedder)).count("meaning") == 1


def test_search_stays_inside_its_scope(conn: sqlite3.Connection, embedder) -> None:
    def found(scope: Scope) -> list[str]:
        return names(search(conn, "the forgetting curve", embedder=embedder, scope=scope))

    assert found(Scope(source="pond")) == ["words"]
    assert found(Scope(goal="Learn faster")) == ["both", "meaning"]


def test_a_reranker_has_the_last_word_on_the_order(conn: sqlite3.Connection, embedder) -> None:
    reranker = LastFirst()

    found = search(conn, "the forgetting curve", embedder=embedder, reranker=reranker)

    assert names(found) == ["meaning", "words", "both"]
    assert reranker.read == [
        "The forgetting curve is steepest in the first day.",
        "Ebbinghaus drew the forgetting curve in 1885.",
        "Forgetting is fast Gist.",
    ]


def test_a_reranker_drops_what_it_judges_not_to_answer_the_query(
    conn: sqlite3.Connection, embedder
) -> None:
    found = search(conn, "the forgetting curve", embedder=embedder, reranker=OnlyCurves())

    assert names(found) == ["both", "words"]


def test_the_reranker_reads_only_the_best_of_the_merged_list(
    conn: sqlite3.Connection, embedder
) -> None:
    db.upsert_items(conn, [an_item(f"n{n}", f"Forgetting, note {n}.") for n in range(40)])
    reranker = LastFirst()
    merged = search(conn, "forgetting", embedder=embedder, limit=100)

    found = search(conn, "forgetting", embedder=embedder, reranker=reranker, limit=100)

    assert len(merged.hits) > RERANK_POOL
    assert reranker.read == [hit.excerpt for hit in merged.hits[:RERANK_POOL]]
    assert len(found.hits) == RERANK_POOL


def test_a_model_that_cannot_be_loaded_costs_its_step_not_the_search(
    conn: sqlite3.Connection, embedder
) -> None:
    by_word = search(conn, "the forgetting curve", embedder=Unloadable())
    unranked = search(conn, "the forgetting curve", embedder=embedder, reranker=Unloadable())

    assert names(by_word) == ["words", "both"]
    assert by_word.skipped == ["search by meaning (no network)"]
    assert names(unranked) == ["both", "words", "meaning"]
    assert unranked.skipped == ["reranking (no network)"]
