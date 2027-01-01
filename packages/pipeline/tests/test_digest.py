from datetime import UTC, date, datetime

from engram_core.models import Chunk, Item
from engram_pipeline import digest

NOW = datetime(2027, 1, 1, tzinfo=UTC)
SINCE, UNTIL = date(2026, 12, 25), date(2027, 1, 1)


def a_chunk(title: str, goal: str | None, url: str | None = "https://example.com/a") -> Chunk:
    item = Item.capture(source="pond", url=url, text="text", captured_at=NOW, method="test")
    why = "It saves time." if goal else None
    return Chunk(title, item, title, "The gist.", goal, why, "What is it?", NOW)


def test_chunks_are_grouped_by_goal_with_their_source() -> None:
    page = digest.render([a_chunk("Spaced reviews beat cramming", "Learn faster")], SINCE, UNTIL)

    assert page.splitlines() == [
        "# Digest: 2026-12-25 to 2027-01-01",
        "",
        "## Learn faster",
        "",
        "### Spaced reviews beat cramming",
        "",
        "The gist.",
        "",
        "- Why: It saves time.",
        "- Recall: What is it?",
        "- Source: [pond](https://example.com/a), saved 2027-01-01",
    ]


def test_chunks_with_no_goal_come_last() -> None:
    page = digest.render([a_chunk("Stray", None), a_chunk("Kept", "Learn faster")], SINCE, UNTIL)

    headings = [line for line in page.splitlines() if line.startswith("## ")]
    assert headings == ["## Learn faster", "## No goal"]


def test_a_source_without_a_link_is_named_plainly() -> None:
    page = digest.render([a_chunk("Offline", "Learn faster", url=None)], SINCE, UNTIL)

    assert "- Source: pond, saved 2027-01-01" in page


def test_an_empty_period_says_so() -> None:
    assert "Nothing new in this period." in digest.render([], SINCE, UNTIL)
