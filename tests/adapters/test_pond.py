import json
from pathlib import Path

import pytest

from engram.adapters.pond import Pond
from engram.core.errors import NotConfiguredError

# The shape Pond 2.13 writes for a bookmarked post (info schema 4), trimmed to what is read.
TWEET = {
    "schema": 4,
    "id": "01JTWEET",
    "source": "twitter",
    "sourceId": "1234567890",
    "url": "https://x.com/someone/status/1234567890",
    "title": "Spaced repetition works because forgetting is predictable.",
    "description": "Spaced repetition works because forgetting is predictable.\n\nReview early.",
    "author": "someone",
    "notes": None,
    "tags": [],
    "folderIds": [],
    "savedAt": "2026-12-30T09:15:00.000Z",
    "createdAt": "2026-12-30T09:15:01.000Z",
    "deletedAt": None,
    "files": [],
}


def write_save(library: Path, save_id: str, **fields: object) -> Path:
    folder = library / "items" / f"{save_id}.info"
    folder.mkdir(parents=True)
    record = folder / "info.json"
    record.write_text(json.dumps(TWEET | {"id": save_id} | fields))
    return record


def test_reads_a_saved_post(tmp_path: Path) -> None:
    write_save(tmp_path, "01JTWEET")
    (item,) = Pond(tmp_path).fetch(None)

    assert item.source == "pond"
    assert item.method == "folder"
    assert item.url == "https://x.com/someone/status/1234567890"
    assert item.text == TWEET["description"]
    assert item.captured_at.isoformat() == "2026-12-30T09:15:00+00:00"


def test_keeps_a_title_that_says_more_than_the_description_and_adds_notes(tmp_path: Path) -> None:
    write_save(
        tmp_path,
        "01JLINK",
        url="https://example.com/fsrs",
        title="How FSRS schedules reviews",
        description="A walk through the algorithm.",
        notes="Use for the review loop.",
    )
    (item,) = Pond(tmp_path).fetch(None)
    assert item.text == (
        "How FSRS schedules reviews\n\nA walk through the algorithm.\n\nUse for the review loop."
    )


def test_drops_a_title_pond_cut_from_a_long_first_line(tmp_path: Path) -> None:
    line = "word " * 30
    write_save(tmp_path, "01JLONG", title=line[:89].rstrip() + "…", description=line)
    (item,) = Pond(tmp_path).fetch(None)
    assert item.text == line.strip()


def test_skips_deleted_textless_and_unreadable_saves(tmp_path: Path) -> None:
    write_save(tmp_path, "01JDELETED", deletedAt="2026-12-31T00:00:00.000Z")
    write_save(tmp_path, "01JEMPTY", title=None, description=None, notes=None)
    write_save(tmp_path, "01JCORRUPT").write_text("{not json")
    write_save(tmp_path, "01JGOOD", url="https://example.com/kept")

    assert [item.url for item in Pond(tmp_path).fetch(None)] == ["https://example.com/kept"]


def test_falls_back_to_the_file_time_when_the_record_has_no_dates(tmp_path: Path) -> None:
    write_save(tmp_path, "01JNODATE", savedAt=None, createdAt=None)
    (item,) = Pond(tmp_path).fetch(None)
    assert item.captured_at.tzinfo is not None


def test_reports_a_missing_library(tmp_path: Path) -> None:
    with pytest.raises(NotConfiguredError, match="no Pond library"):
        list(Pond(tmp_path / "absent").fetch(None))


def test_finds_the_library_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_save(tmp_path, "01JTWEET")
    monkeypatch.setenv("ENGRAM_POND_LIBRARY", str(tmp_path))
    assert len(list(Pond().fetch(None))) == 1


def test_a_save_with_no_url_stays_the_same_item_when_it_is_edited(tmp_path: Path) -> None:
    record = write_save(tmp_path, "01JNOTE", url=None, title="", description="First wording.")
    (before,) = Pond(tmp_path).fetch(None)
    record.write_text(
        json.dumps(TWEET | {"id": "01JNOTE", "url": None, "description": "Reworded."})
    )
    (after,) = Pond(tmp_path).fetch(None)

    assert before.url is None
    assert after.id == before.id
    assert after.content_hash != before.content_hash


def test_two_saves_with_no_url_and_the_same_text_are_two_items(tmp_path: Path) -> None:
    for save_id in ("01JNOTE", "01KNOTE"):
        write_save(tmp_path, save_id, url=None, title="", description="Same words.")
    first, second = Pond(tmp_path).fetch(None)
    assert first.id != second.id
