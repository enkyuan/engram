from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from engram_adapters import gdocs
from engram_adapters.base import NotConfiguredError
from engram_adapters.gdocs import GoogleDocs

API = "https://www.googleapis.com/drive/v3"

# Response shapes follow Drive v3 `files.list` and `files.export`.
FIRST_PAGE = {
    "nextPageToken": "page-2",
    "files": [
        {
            "id": "doc-1",
            "name": "Lecture 4",
            "modifiedTime": "2026-12-30T09:15:00.000Z",
            "webViewLink": "https://docs.google.com/document/d/doc-1/edit",
        }
    ],
}
SECOND_PAGE = {
    "files": [
        {
            "id": "doc-2",
            "name": "Lecture 5",
            "modifiedTime": "2026-12-31T10:00:00.000Z",
            "webViewLink": "https://docs.google.com/document/d/doc-2/edit",
        }
    ]
}


class FakeDrive:
    """Answers like Drive, and records what it was asked."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path.endswith("/export"):
            assert request.url.params["mimeType"] == "text/markdown"
            return httpx.Response(200, text=f"Notes from {request.url.path.split('/')[-2]}.")
        second = request.url.params.get("pageToken") == "page-2"
        return httpx.Response(200, json=SECOND_PAGE if second else FIRST_PAGE)

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=API, transport=httpx.MockTransport(self))


@pytest.fixture(autouse=True)
def folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENGRAM_GDOCS_FOLDER", "folder-id")


def test_every_page_of_documents_becomes_items() -> None:
    fake = FakeDrive()
    first, second = GoogleDocs(fake.client()).fetch(None)

    assert (first.source, first.method) == ("google-docs", "api")
    assert first.url == "https://docs.google.com/document/d/doc-1/edit"
    assert first.text == "# Lecture 4\n\nNotes from doc-1."
    assert first.captured_at == datetime(2026, 12, 30, 9, 15, tzinfo=UTC)
    assert second.text == "# Lecture 5\n\nNotes from doc-2."


def test_lists_only_documents_in_the_folder() -> None:
    fake = FakeDrive()
    list(GoogleDocs(fake.client()).fetch(None))

    assert fake.requests[0].url.params["q"] == (
        "'folder-id' in parents"
        " and mimeType = 'application/vnd.google-apps.document'"
        " and trashed = false"
    )


def test_a_later_sync_asks_only_for_newer_documents() -> None:
    fake = FakeDrive()
    list(GoogleDocs(fake.client()).fetch(datetime(2026, 12, 30, 9, 15, tzinfo=UTC)))

    query = fake.requests[0].url.params["q"]
    assert query.endswith(" and modifiedTime > '2026-12-30T09:15:00+00:00'")


def test_is_skipped_until_a_folder_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENGRAM_GDOCS_FOLDER")
    with pytest.raises(NotConfiguredError, match="ENGRAM_GDOCS_FOLDER"):
        list(GoogleDocs().fetch(None))


def test_is_skipped_until_signed_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gdocs, "TOKEN_FILE", tmp_path / "absent.json")
    with pytest.raises(NotConfiguredError, match="engram login"):
        list(GoogleDocs().fetch(None))


def test_login_asks_for_the_client_file_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gdocs, "CLIENT_FILE", tmp_path / "absent.json")
    with pytest.raises(NotConfiguredError, match="OAuth client file"):
        gdocs.login()
