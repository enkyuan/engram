import json
import plistlib
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from engram_adapters.safari import SafariCloudTabs, SafariReadingList, SafariTabs
from engram_core.errors import NotConfiguredError


def test_tabs_become_items_and_non_web_tabs_are_left_out() -> None:
    tabs = [
        {"url": "https://example.com/fsrs", "title": "How FSRS works"},
        {"url": "favorites://", "title": "Favourites"},
        {"url": None, "title": "Untitled"},
        {"url": "https://example.com/untitled", "title": ""},
    ]
    first, second = SafariTabs(lambda: json.dumps(tabs)).fetch(None)

    assert (first.source, first.method) == ("safari-tabs", "osascript")
    assert (first.url, first.text) == ("https://example.com/fsrs", "How FSRS works")
    assert second.text == "https://example.com/untitled"


def test_tabs_are_skipped_off_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(NotConfiguredError, match="macOS"):
        list(SafariTabs().fetch(None))


def write_bookmarks(path: Path) -> None:
    added = datetime(2026, 12, 30, 9, 15, tzinfo=UTC)
    reading_list = {
        "Title": "com.apple.ReadingList",
        "Children": [
            {
                "URLString": "https://example.com/memory",
                "URIDictionary": {"title": "On memory"},
                "ReadingList": {"DateAdded": added, "PreviewText": "Forgetting is predictable."},
            },
            {"URLString": "https://example.com/bare", "URIDictionary": {}, "ReadingList": {}},
        ],
    }
    favourites = {
        "Title": "BookmarksBar",
        "Children": [{"URLString": "https://example.com/bookmark"}],
    }
    with path.open("wb") as file:
        plistlib.dump({"Children": [favourites, reading_list]}, file, aware_datetime=True)


def test_reading_list_entries_become_items(tmp_path: Path) -> None:
    bookmarks = tmp_path / "Bookmarks.plist"
    write_bookmarks(bookmarks)
    first, second = SafariReadingList(bookmarks).fetch(None)

    assert (first.source, first.method) == ("safari-reading-list", "plist")
    assert first.url == "https://example.com/memory"
    assert first.text == "On memory\n\nForgetting is predictable."
    assert first.captured_at == datetime(2026, 12, 30, 9, 15, tzinfo=UTC)
    assert second.text == "https://example.com/bare"


def test_icloud_tabs_become_items(tmp_path: Path) -> None:
    database = tmp_path / "Cloud Tabs.db"
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute("CREATE TABLE cloud_tabs (tab_uuid TEXT, device_uuid TEXT, title, url)")
        conn.executemany(
            "INSERT INTO cloud_tabs (title, url) VALUES (?, ?)",
            [("Phone tab", "https://example.com/phone"), (None, "https://example.com/untitled")],
        )
    first, second = SafariCloudTabs(database).fetch(None)

    assert (first.source, first.method) == ("safari-icloud-tabs", "sqlite")
    assert (first.url, first.text) == ("https://example.com/phone", "Phone tab")
    assert second.text == "https://example.com/untitled"


@pytest.mark.parametrize("adapter", [SafariReadingList, SafariCloudTabs])
def test_files_that_cannot_be_read_are_reported(
    adapter: type[SafariReadingList | SafariCloudTabs], tmp_path: Path
) -> None:
    with pytest.raises(NotConfiguredError, match="Full Disk Access"):
        list(adapter(tmp_path / "absent").fetch(None))
