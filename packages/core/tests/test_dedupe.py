from datetime import UTC, datetime

import pytest

from engram_core.dedupe import canonical_url, content_hash
from engram_core.models import Item

NOW = datetime(2027, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    "url",
    [
        "HTTPS://Example.com/post/",
        "https://example.com/post#section",
        "https://example.com/post?utm_source=x&fbclid=abc",
        "  https://example.com/post  ",
    ],
)
def test_canonical_url_ignores_what_does_not_identify_the_page(url: str) -> None:
    assert canonical_url(url) == "https://example.com/post"


def test_canonical_url_keeps_meaningful_query_in_a_stable_order() -> None:
    assert canonical_url("https://example.com/?b=2&a=1") == canonical_url(
        "https://example.com/?a=1&b=2"
    )
    assert canonical_url("https://example.com/?a=1") != canonical_url("https://example.com/?a=2")


def test_content_hash_ignores_whitespace_and_unicode_form() -> None:
    assert content_hash("caf\u00e9  au\nlait") == content_hash("cafe\u0301 au lait")
    assert content_hash("one") != content_hash("two")


def test_same_url_from_two_sources_is_one_item() -> None:
    bookmark = Item.capture(
        source="pond", url="https://example.com/a/", text="x", captured_at=NOW, method="folder"
    )
    tab = Item.capture(
        source="safari", url="https://example.com/a#top", text="y", captured_at=NOW, method="api"
    )
    assert bookmark.id == tab.id
    assert bookmark.content_hash != tab.content_hash


def test_items_without_a_url_are_identified_by_content() -> None:
    first = Item.capture(source="calls", text="same words", captured_at=NOW, method="whisper")
    again = Item.capture(source="calls", text="same  words", captured_at=NOW, method="whisper")
    other = Item.capture(source="calls", text="other words", captured_at=NOW, method="whisper")
    assert first.id == again.id
    assert first.id != other.id
