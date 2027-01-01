"""Safari: open tabs, the Reading List, and tabs open on your other devices.

Each lives in a different place and needs a different macOS permission, so each
is its own adapter and is skipped on its own when it cannot be read.
"""

import json
import plistlib
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Iterable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from engram_adapters.base import NotConfiguredError
from engram_core.models import Item

SAFARI = Path.home() / "Library" / "Safari"

# Asks Safari for its tabs without launching it when it is not running.
_TABS_SCRIPT = """
const safari = Application("Safari");
const tabs = safari.running()
  ? safari.windows().flatMap((w) => w.tabs().map((t) => ({ url: t.url(), title: t.name() })))
  : [];
JSON.stringify(tabs);
"""


class SafariTabs:
    """The tabs open in Safari on this Mac. Needs Automation permission for Safari."""

    source = "safari-tabs"

    def __init__(self, run_script: Callable[[], str] | None = None) -> None:
        self._run_script = run_script or _run_tabs_script

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        now = datetime.now(UTC)
        for tab in json.loads(self._run_script()):
            if _is_web_page(tab.get("url")):
                yield Item.capture(
                    source=self.source,
                    url=tab["url"],
                    text=tab.get("title") or tab["url"],
                    captured_at=now,
                    method="osascript",
                )


class SafariReadingList:
    """The Reading List, from Safari's bookmarks file. Needs Full Disk Access."""

    source = "safari-reading-list"

    def __init__(self, bookmarks: Path = SAFARI / "Bookmarks.plist") -> None:
        self._bookmarks = bookmarks

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        try:
            with self._bookmarks.open("rb") as file:
                root = plistlib.load(file, aware_datetime=True)
        except OSError as error:
            raise _unreadable(self._bookmarks) from error
        now = datetime.now(UTC)
        for folder in root.get("Children", []):
            if folder.get("Title") != "com.apple.ReadingList":
                continue
            for entry in folder.get("Children", []):
                details = entry.get("ReadingList", {})
                title = entry.get("URIDictionary", {}).get("title", "")
                preview = details.get("PreviewText", "")
                yield Item.capture(
                    source=self.source,
                    url=entry["URLString"],
                    text="\n\n".join(part for part in (title, preview) if part)
                    or entry["URLString"],
                    captured_at=details.get("DateAdded", now),
                    method="plist",
                )


class SafariCloudTabs:
    """Tabs open in Safari on your other devices, from its iCloud tabs database.

    Needs Full Disk Access.
    """

    source = "safari-icloud-tabs"

    def __init__(self, database: Path = SAFARI / "CloudTabs.db") -> None:
        self._database = database

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        read_only = f"file:{quote(str(self._database))}?mode=ro"
        try:
            with closing(sqlite3.connect(read_only, uri=True)) as conn:
                tabs = conn.execute("SELECT url, title FROM cloud_tabs").fetchall()
        except sqlite3.OperationalError as error:
            raise _unreadable(self._database) from error
        now = datetime.now(UTC)
        for url, title in tabs:
            if _is_web_page(url):
                yield Item.capture(
                    source=self.source,
                    url=url,
                    text=title or url,
                    captured_at=now,
                    method="sqlite",
                )


def _run_tabs_script() -> str:
    if sys.platform != "darwin":
        raise NotConfiguredError("Safari needs macOS")
    try:
        result = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", _TABS_SCRIPT],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as error:
        raise NotConfiguredError(f"could not ask Safari: {error.stderr.strip()}") from error
    return result.stdout


def _is_web_page(url: object) -> bool:
    return isinstance(url, str) and url.startswith(("http://", "https://"))


def _unreadable(path: Path) -> NotConfiguredError:
    return NotConfiguredError(
        f"cannot read {path}; this needs macOS and Full Disk Access for your terminal"
    )
