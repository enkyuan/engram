import json
import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import anthropic
import httpx2
import pytest

from engram_core import chunks, db
from engram_core.errors import NotConfiguredError
from engram_core.models import Item
from engram_pipeline import chunk

DRAFT = {
    "title": "Spaced reviews beat cramming",
    "gist": "Reviews spread over days are remembered longer than the same reviews in one sitting.",
    "goal": "Learn faster",
    "why": "The same recall for less study time.",
    "question": "Why space reviews out?",
}


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "engram.db")
    yield connection
    connection.close()


@pytest.fixture
def goals(tmp_path: Path) -> Path:
    path = tmp_path / "goals.md"
    path.write_text("- Learn faster\n", encoding="utf-8")
    return path


def an_item(name: str = "spacing") -> Item:
    return Item.capture(
        source="test",
        url=f"https://example.com/{name}",
        text=f"{name}: " + "Spacing reviews out over days beats cramming them together. " * 3,
        captured_at=datetime(2027, 1, 1, tzinfo=UTC),
        method="test",
    )


def claude(
    reply: Callable[[dict], httpx2.Response], requests: list[dict] | None = None
) -> anthropic.Anthropic:
    """A real client whose requests are answered by `reply` instead of the network."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        if requests is not None:
            requests.append(body)
        return reply(body)

    return anthropic.Anthropic(
        api_key="test",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )


def message(drafts: list[dict], stop_reason: str = "end_turn") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": json.dumps({"chunks": drafts})}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        },
    )


def error(status: int, kind: str) -> httpx2.Response:
    return httpx2.Response(status, json={"type": "error", "error": {"type": kind, "message": "no"}})


def test_an_item_becomes_chunks_tied_to_a_goal(conn: sqlite3.Connection, goals: Path) -> None:
    item = an_item()
    db.upsert_items(conn, [item])
    requests: list[dict] = []

    made, waiting = chunk.chunk_new(
        conn, goals, limit=10, client=claude(lambda _: message([DRAFT]), requests)
    )

    assert (made, waiting) == (1, 0)
    [saved] = chunks.unembedded(conn)
    assert (saved.title, saved.goal, saved.question) == (
        DRAFT["title"],
        DRAFT["goal"],
        DRAFT["question"],
    )
    assert saved.item == item
    [request] = requests
    assert request["messages"] == [{"role": "user", "content": item.text}]
    assert "- Learn faster" in request["system"][0]["text"]
    assert request["output_config"]["format"]["type"] == "json_schema"


def test_rerunning_asks_nothing_new(conn: sqlite3.Connection, goals: Path) -> None:
    db.upsert_items(conn, [an_item()])
    requests: list[dict] = []
    client = claude(lambda _: message([DRAFT]), requests)

    chunk.chunk_new(conn, goals, limit=10, client=client)
    again = chunk.chunk_new(conn, goals, limit=10, client=client)

    assert again == (0, 0)
    assert len(requests) == 1


def test_an_item_with_nothing_worth_keeping_is_done_without_chunks(
    conn: sqlite3.Connection, goals: Path
) -> None:
    db.upsert_items(conn, [an_item()])

    result = chunk.chunk_new(conn, goals, limit=10, client=claude(lambda _: message([])))

    assert result == (0, 0)
    assert chunks.unchunked_items(conn, chunk.MIN_CHARS, chunk.MAX_CHARS) == []


def test_the_limit_leaves_the_rest_for_the_next_run(conn: sqlite3.Connection, goals: Path) -> None:
    db.upsert_items(conn, [an_item("one"), an_item("two"), an_item("three")])

    result = chunk.chunk_new(conn, goals, limit=2, client=claude(lambda _: message([DRAFT])))

    assert result == (2, 1)


def test_without_goals_nothing_is_sent(conn: sqlite3.Connection, tmp_path: Path) -> None:
    db.upsert_items(conn, [an_item()])
    requests: list[dict] = []

    with pytest.raises(NotConfiguredError, match="write your goals"):
        chunk.chunk_new(
            conn, tmp_path / "missing.md", limit=10, client=claude(lambda _: message([]), requests)
        )

    assert requests == []


def test_a_rejected_sign_in_is_reported_as_not_set_up(
    conn: sqlite3.Connection, goals: Path
) -> None:
    db.upsert_items(conn, [an_item()])
    client = claude(lambda _: error(401, "authentication_error"))

    with pytest.raises(NotConfiguredError, match="sign-in"):
        chunk.chunk_new(conn, goals, limit=10, client=client)


def test_missing_credentials_are_reported_as_not_set_up(
    conn: sqlite3.Connection, goals: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db.upsert_items(conn, [an_item()])
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))  # no saved `ant` profile either

    with pytest.raises(NotConfiguredError, match="ant auth login"):
        chunk.chunk_new(conn, goals, limit=10)


@pytest.mark.parametrize(
    ("status", "kind"), [(529, "overloaded_error"), (400, "invalid_request_error")]
)
def test_an_api_error_stops_the_run_and_keeps_the_items_waiting(
    conn: sqlite3.Connection, goals: Path, status: int, kind: str
) -> None:
    db.upsert_items(conn, [an_item("one"), an_item("two")])
    requests: list[dict] = []

    result = chunk.chunk_new(
        conn, goals, limit=10, client=claude(lambda _: error(status, kind), requests)
    )

    assert result == (0, 2)
    assert len(requests) == 1


def test_two_ideas_with_the_same_title_are_both_kept(conn: sqlite3.Connection, goals: Path) -> None:
    db.upsert_items(conn, [an_item()])

    result = chunk.chunk_new(
        conn, goals, limit=10, client=claude(lambda _: message([DRAFT, DRAFT]))
    )

    assert result == (2, 0)


def test_a_cut_off_reply_leaves_the_item_for_the_next_run(
    conn: sqlite3.Connection, goals: Path
) -> None:
    db.upsert_items(conn, [an_item()])
    client = claude(lambda _: message([DRAFT], stop_reason="schema_enforcement_failed"))

    result = chunk.chunk_new(conn, goals, limit=10, client=client)

    assert result == (0, 1)


def test_a_declined_item_is_done_without_chunks(conn: sqlite3.Connection, goals: Path) -> None:
    db.upsert_items(conn, [an_item()])

    result = chunk.chunk_new(
        conn, goals, limit=10, client=claude(lambda _: message([], stop_reason="refusal"))
    )

    assert result == (0, 0)
