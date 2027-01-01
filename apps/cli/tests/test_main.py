from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

import engram_adapters
from engram_cli.main import app
from engram_core.errors import NotConfiguredError
from engram_core.models import Item

runner = CliRunner()


class FakeAdapter:
    source = "fake"

    def __init__(self) -> None:
        self.seen: list[datetime | None] = []

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        self.seen.append(since)
        yield Item.capture(
            source=self.source,
            url="https://example.com/holmes",
            text="A well-organised mind keeps only the tools it needs.",
            captured_at=datetime(2027, 1, 1, tzinfo=UTC),
            method="test",
        )


class UnconfiguredAdapter:
    source = "absent"

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        raise NotConfiguredError("set ENGRAM_ABSENT")


class BrokenAdapter:
    source = "broken"

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        raise ConnectionError("the network is down")


def test_sync_reports_a_source_that_fails_and_still_runs_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (BrokenAdapter(), FakeAdapter()))

    result = runner.invoke(app, ["sync", "--db", str(tmp_path / "engram.db")])

    assert result.exit_code == 1
    assert "broken: failed (the network is down)" in result.output
    assert "fake: 1 new or changed" in result.output


def test_sync_skips_a_source_that_is_not_set_up_and_carries_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (UnconfiguredAdapter(), FakeAdapter()))
    result = runner.invoke(app, ["sync", "--db", str(tmp_path / "engram.db")])

    assert result.exit_code == 0
    assert "absent: skipped (set ENGRAM_ABSENT)" in result.output
    assert "fake: 1 new or changed" in result.output


def test_sync_tells_each_source_when_it_last_captured_something(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = FakeAdapter()
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (adapter,))
    db_path = str(tmp_path / "engram.db")

    runner.invoke(app, ["sync", "--db", db_path])
    runner.invoke(app, ["sync", "--db", db_path])

    assert adapter.seen == [None, datetime(2027, 1, 1, tzinfo=UTC)]


def test_sync_then_search_finds_the_item(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engram_adapters, "ADAPTERS", (FakeAdapter(),))
    db_path = str(tmp_path / "engram.db")

    first = runner.invoke(app, ["sync", "--db", db_path])
    again = runner.invoke(app, ["sync", "--db", db_path])
    found = runner.invoke(app, ["search", "organised mind", "--db", db_path])

    assert "fake: 1 new or changed" in first.output
    assert "fake: 0 new or changed" in again.output
    assert found.exit_code == 0
    assert "https://example.com/holmes" in found.output


def test_database_path_can_come_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "from-env.db"
    monkeypatch.setenv("ENGRAM_DB", str(db_path))
    assert runner.invoke(app, ["search", "anything"]).exit_code == 0
    assert db_path.exists()
