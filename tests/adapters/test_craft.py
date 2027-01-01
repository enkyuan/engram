from datetime import UTC, datetime

import httpx
import pytest

from engram.adapters import craft
from engram.adapters.craft import Craft, CraftError
from engram.core.errors import NotConfiguredError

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
        self.retry_after = "7"
        self.broken = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        query = request.url.params
        if self.broken:
            return httpx.Response(500)
        if request.url.path.endswith("/blocks"):
            return httpx.Response(200, json=PAGES[query["id"]])
        if query.get("location") == "trash":
            return httpx.Response(200, json={"items": [{"id": "doc-gone"}]})
        if self.rate_limited_once:
            self.rate_limited_once = False
            return httpx.Response(429, headers={"Retry-After": self.retry_after})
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


def test_waits_a_default_time_when_the_limit_is_given_as_a_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []
    monkeypatch.setattr(craft.time, "sleep", waits.append)
    fake = FakeCraft()
    fake.rate_limited_once = True
    fake.retry_after = "Fri, 01 Jan 2027 09:00:00 GMT"

    assert len(list(Craft(fake.client()).fetch(None))) == 1
    assert waits == [10.0]


def test_an_error_from_craft_does_not_reveal_the_connection_url() -> None:
    fake = FakeCraft()
    fake.broken = True

    with pytest.raises(CraftError) as raised:
        list(Craft(fake.client()).fetch(None))

    assert str(raised.value) == "Craft answered 500 for /documents"


def test_a_connection_url_that_is_not_https_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENGRAM_CRAFT_URL", "http://connect.craft.do/links/SECRET/api/v1")

    with pytest.raises(NotConfiguredError, match="must start with https://"):
        list(Craft().fetch(None))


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
