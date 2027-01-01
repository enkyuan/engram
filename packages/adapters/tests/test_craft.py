from datetime import UTC, datetime

import httpx
import pytest

from engram_adapters import craft
from engram_adapters.base import NotConfiguredError
from engram_adapters.craft import Craft

BASE = "https://connect.craft.do/links/SECRET/api/v1"

# Response shapes follow Craft's API for documents (`/documents`) and content (`/blocks`).
DOCUMENTS = [
    {
        "id": "doc-1",
        "title": "Memory",
        "lastModifiedAt": "2026-12-30T09:15:00.000Z",
        "clickableLink": "craftdocs://open?blockId=doc-1&spaceId=space",
    },
    {"id": "doc-2", "title": "Untitled"},
    {"id": "doc-gone", "title": "Deleted"},
]
PAGES = {
    "doc-1": {
        "id": "doc-1",
        "type": "page",
        "markdown": "Memory",
        "content": [
            {"id": "b1", "type": "text", "markdown": "Forgetting is predictable."},
            {
                "id": "b2",
                "type": "text",
                "markdown": "## Review",
                "content": [{"id": "b3", "type": "text", "markdown": "- at the edge"}],
            },
        ],
    },
    "doc-2": {"id": "doc-2", "type": "page", "markdown": ""},
}


class FakeCraft:
    """Answers like Craft, and records what it was asked."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.rate_limited_once = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        query = request.url.params
        if request.url.path.endswith("/blocks"):
            return httpx.Response(200, json=PAGES[query["id"]])
        if query.get("location") == "trash":
            return httpx.Response(200, json={"items": [{"id": "doc-gone"}]})
        if self.rate_limited_once:
            self.rate_limited_once = False
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json={"items": DOCUMENTS})

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=BASE, transport=httpx.MockTransport(self))


def test_documents_become_items_and_trashed_or_empty_ones_are_left_out() -> None:
    fake = FakeCraft()
    (item,) = Craft(fake.client()).fetch(None)

    assert (item.source, item.method) == ("craft", "api")
    assert item.url == "craftdocs://open?blockId=doc-1&spaceId=space"
    assert item.text == "Memory\nForgetting is predictable.\n## Review\n- at the edge"
    assert item.captured_at == datetime(2026, 12, 30, 9, 15, tzinfo=UTC)
    assert str(fake.requests[-1].url).startswith(f"{BASE}/blocks?id=doc-2")


def test_a_later_sync_asks_only_for_recent_edits() -> None:
    fake = FakeCraft()
    list(Craft(fake.client()).fetch(datetime(2026, 12, 30, 0, 30, tzinfo=UTC)))

    listing = fake.requests[1].url.params
    assert listing["lastModifiedDateGte"] == "2026-12-29"


def test_waits_out_the_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr(craft.time, "sleep", waits.append)
    fake = FakeCraft()
    fake.rate_limited_once = True

    assert len(list(Craft(fake.client()).fetch(None))) == 1
    assert waits == [7.0]


def test_is_skipped_until_a_connection_url_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENGRAM_CRAFT_URL", raising=False)
    with pytest.raises(NotConfiguredError, match="ENGRAM_CRAFT_URL"):
        list(Craft().fetch(None))


def test_connects_with_the_url_and_key_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENGRAM_CRAFT_URL", BASE)
    monkeypatch.setenv("ENGRAM_CRAFT_KEY", "pdk_secret")
    with craft._connect() as client:
        request = client.build_request("GET", "/documents")

    assert str(request.url) == f"{BASE}/documents"
    assert request.headers["Authorization"] == "Bearer pdk_secret"
