import json
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

import engram_adapters
from engram_cli import main
from engram_core import db
from engram_core.errors import NotConfiguredError
from engram_core.models import Item

runner = CliRunner()
NOW = datetime.now(UTC)


class OneNote:
    source = "notes"

    def __init__(self) -> None:
        self.fetches = 0

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        self.fetches += 1
        yield Item.capture(
            source=self.source,
            url="https://example.com/spacing",
            text=(
                "Spaced reviews beat cramming. Reviews spread over days are remembered "
                "longer than the same reviews in one sitting."
            ),
            captured_at=NOW,
            method="test",
        )


@pytest.fixture
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A database that one sync has filled with an item, its chunk and the chunk's vector."""
    path = tmp_path / "engram.db"
    monkeypatch.setenv("ENGRAM_DB", str(path))
    goals = tmp_path / "goals.md"
    goals.write_text("Learn faster\n", encoding="utf-8")
    monkeypatch.setenv("ENGRAM_GOALS", str(goals))
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (OneNote(),))
    result = runner.invoke(main.app, ["sync"])
    assert result.exit_code == 0, result.output
    assert "chunks: 1 new" in result.output
    assert "vectors: 1 new" in result.output
    return path


def test_sync_reports_chunking_as_skipped_until_goals_are_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (OneNote(),))

    result = runner.invoke(main.app, ["sync", "--db", str(tmp_path / "engram.db")])

    assert result.exit_code == 0, result.output
    assert "notes: 1 new or changed" in result.output
    assert "chunks: skipped (write your goals in" in result.output
    assert "vectors: 0 new" in result.output


def test_a_second_sync_makes_nothing_new(db_path: Path) -> None:
    result = runner.invoke(main.app, ["sync"])

    assert "notes: 0 new or changed" in result.output
    assert "chunks: 0 new" in result.output
    assert "vectors: 0 new" in result.output


def test_search_finds_an_item_by_its_words_and_shows_where_they_are(db_path: Path) -> None:
    result = runner.invoke(main.app, ["search", "crammed"])

    assert result.output == (
        "notes\thttps://example.com/spacing\t"
        "Spaced reviews beat cramming. Reviews spread over days are remembered "
        "longer than the same reviews in one sitting.\n"
    )


def test_search_finds_an_item_by_meaning_when_no_word_matches(db_path: Path) -> None:
    result = runner.invoke(main.app, ["search", "how should I study?"])

    assert result.output.startswith("notes\thttps://example.com/spacing\tSpaced reviews beat")


def test_search_can_have_a_local_model_reorder_the_results(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class PrefersTheNightBefore:
        def score(self, query: str, passages: Sequence[str]) -> list[float]:
            return [2.0 if "night" in passage else 1.0 for passage in passages]

    late = Item.capture(
        source="late",
        url="https://example.com/night",
        text="Cramming the night before feels productive.",
        captured_at=NOW,
        method="test",
    )
    with closing(db.connect(db_path)) as conn:
        db.upsert_items(conn, [late])
    monkeypatch.setattr(main.rerank, "CrossEncoder", PrefersTheNightBefore)

    merged = runner.invoke(main.app, ["search", "cramming"])
    reranked = runner.invoke(main.app, ["search", "--rerank", "cramming"])

    assert [line.split("\t")[0] for line in merged.output.splitlines()] == ["notes", "late"]
    assert [line.split("\t")[0] for line in reranked.output.splitlines()] == ["late", "notes"]


def test_search_refuses_a_limit_below_one(db_path: Path) -> None:
    result = runner.invoke(main.app, ["search", "--limit", "0", "cramming"])

    assert result.exit_code == 2


def test_search_says_which_step_it_left_out_and_still_answers(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Offline:
        def score(self, query: str, passages: Sequence[str]) -> list[float]:
            raise NotConfiguredError("no network")

    monkeypatch.setattr(main.rerank, "CrossEncoder", Offline)

    result = runner.invoke(main.app, ["search", "--rerank", "cramming"])

    assert result.exit_code == 0
    assert "Left out: reranking (no network)" in result.stderr
    assert result.stdout.startswith("notes\t")


def test_search_can_be_narrowed_to_a_source_recent_days_and_a_goal(db_path: Path) -> None:
    def found(*narrowed: str) -> int:
        return runner.invoke(main.app, ["search", "cramming", *narrowed]).output.count("\n")

    assert found() == 1
    assert found("--source", "notes", "--days", "1", "--goal", "Learn faster") == 1
    assert found("--source", "pond") == 0
    assert found("--days", "0") == 0
    assert found("--goal", "Another goal") == 0


def test_search_can_answer_another_program_in_json(db_path: Path) -> None:
    result = runner.invoke(main.app, ["search", "--json", "--", "-cramming"])

    assert json.loads(result.stdout) == {
        "hits": [
            {
                "source": "notes",
                "url": "https://example.com/spacing",
                "captured_at": NOW.isoformat(),
                "excerpt": (
                    "Spaced reviews beat cramming. Reviews spread over days are remembered "
                    "longer than the same reviews in one sitting."
                ),
            }
        ],
        "skipped": [],
    }


def test_digest_prints_recent_chunks_under_their_goal(db_path: Path) -> None:
    result = runner.invoke(main.app, ["digest"])

    assert "## Learn faster" in result.output
    assert "### Spaced reviews beat cramming." in result.output


def test_digest_can_be_written_into_a_vault(db_path: Path, tmp_path: Path) -> None:
    vault = tmp_path / "vault"

    result = runner.invoke(main.app, ["digest", "--vault", str(vault)])

    [page] = (vault / "digests").glob("*.md")
    assert f"Wrote {page}" in result.output
    assert "### Spaced reviews beat cramming." in page.read_text(encoding="utf-8")
    assert [path.name for path in (vault / "digests").iterdir()] == [page.name]  # no draft left


def test_a_link_planted_where_the_digest_goes_is_replaced_not_followed(
    db_path: Path, tmp_path: Path
) -> None:
    vault, elsewhere = tmp_path / "vault", tmp_path / "elsewhere.txt"
    elsewhere.write_text("untouched", encoding="utf-8")
    (vault / "digests").mkdir(parents=True)
    (vault / "digests" / f"{datetime.now().astimezone().date().isoformat()}.md").symlink_to(
        elsewhere
    )

    result = runner.invoke(main.app, ["digest", "--vault", str(vault)])

    [page] = (vault / "digests").glob("*.md")
    assert result.exit_code == 0, result.output
    assert not page.is_symlink()
    assert "### Spaced reviews beat cramming." in page.read_text(encoding="utf-8")
    assert elsewhere.read_text(encoding="utf-8") == "untouched"


def test_review_asks_what_is_due_and_then_schedules_it(db_path: Path) -> None:
    first = runner.invoke(main.app, ["review"], input="\ny\n")

    assert "[1/1] _____ reviews beat cramming." in first.output
    assert "Spaced reviews beat cramming." in first.output
    assert "Next review: " in first.output
    with closing(sqlite3.connect(db_path)) as conn:
        [(log,)] = conn.execute("SELECT log FROM reviews")
    assert json.loads(log)["rating"] == 3  # "y" is stored as remembered

    second = runner.invoke(main.app, ["review"])

    assert second.output == "Nothing is due.\n"


def test_watch_without_a_pond_library_still_syncs_on_the_clock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = OneNote()
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (adapter,))
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(main.time, "sleep", nap)

    runner.invoke(main.app, ["watch", "--every", "5", "--db", str(tmp_path / "engram.db")])

    assert naps == [300, 300, 300]
    assert adapter.fetches == 3


def test_watch_syncs_at_the_start_and_after_every_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / "My Pond.pond"
    library.mkdir()
    monkeypatch.setenv("ENGRAM_POND_LIBRARY", str(library))
    adapter = OneNote()
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (adapter,))
    watched: list[Path] = []

    def two_changes(path: Path, **_: object) -> Iterator[set]:
        watched.append(path)
        yield {(1, str(path / "items" / "new.info"))}
        yield {(1, str(path / "items" / "newer.info"))}

    monkeypatch.setattr(main.watchfiles, "watch", two_changes)

    result = runner.invoke(main.app, ["watch", "--db", str(tmp_path / "engram.db")])

    assert result.exit_code == 0, result.output
    assert watched == [library]
    assert adapter.fetches == 3


def test_a_failing_stage_is_reported_and_the_later_ones_still_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_disk(conn: sqlite3.Connection, goals_file: Path, embedder: object) -> int:
        raise OSError("the disk is full")

    monkeypatch.setattr(engram_adapters, "ADAPTERS", (OneNote(),))
    monkeypatch.setattr(main, "chunk_new", no_disk)

    result = runner.invoke(main.app, ["sync", "--db", str(tmp_path / "engram.db")])

    assert result.exit_code == 1
    assert "chunks: failed (the disk is full)" in result.output
    assert "vectors: 0 new" in result.output
