"""Google Docs: exports the documents in one Drive folder as Markdown.

Set up once:

1. In Google Cloud, enable the Drive API and create an OAuth client of type
   "Desktop app". Save its JSON file as ~/.engram/google-client.json.
2. Put the folder's id (the last part of its URL) in ENGRAM_GDOCS_FOLDER.
3. Run `engram login` and approve read-only access.
"""

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

import httpx
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from engram.adapters.base import setting
from engram.core.errors import NotConfiguredError
from engram.core.models import Item

CLIENT_FILE = Path.home() / ".engram" / "google-client.json"
TOKEN_FILE = Path.home() / ".engram" / "google-token.json"

_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
_API = "https://www.googleapis.com/drive/v3"
_DOCUMENT = "application/vnd.google-apps.document"


class GoogleDocs:
    source = "google-docs"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        folder = setting("ENGRAM_GDOCS_FOLDER")
        if self._client:
            yield from self._documents(self._client, folder, since)
        else:
            with _connect() as client:
                yield from self._documents(client, folder, since)

    def _documents(
        self, client: httpx.Client, folder: str, since: datetime | None
    ) -> Iterable[Item]:
        query = f"'{folder}' in parents and mimeType = '{_DOCUMENT}' and trashed = false"
        if since:
            query += f" and modifiedTime > '{since.isoformat()}'"
        page = {
            "q": query,
            "fields": "nextPageToken, files(id, name, modifiedTime, webViewLink)",
            "pageSize": "1000",
        }
        while True:
            listing = client.get("/files", params=page).raise_for_status().json()
            for file in listing.get("files", []):
                export = client.get(
                    f"/files/{file['id']}/export", params={"mimeType": "text/markdown"}
                )
                yield Item.capture(
                    source=self.source,
                    url=file["webViewLink"],
                    text=f"# {file['name']}\n\n{export.raise_for_status().text}",
                    captured_at=datetime.fromisoformat(file["modifiedTime"]),
                    method="api",
                )
            if "nextPageToken" not in listing:
                return
            page["pageToken"] = listing["nextPageToken"]


def login() -> None:
    """Open a browser to approve read-only Drive access, and keep the resulting token."""
    if not CLIENT_FILE.is_file():
        raise NotConfiguredError(f"save your Google OAuth client file as {CLIENT_FILE}")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), _SCOPES)
    credentials = flow.run_local_server(port=0)
    TOKEN_FILE.touch(mode=0o600)
    TOKEN_FILE.write_text(credentials.to_json())


def _connect() -> httpx.Client:
    if not TOKEN_FILE.is_file():
        raise NotConfiguredError("run `engram login`")
    credentials = Credentials.from_authorized_user_file(str(TOKEN_FILE), _SCOPES)
    if not credentials.valid:
        try:
            credentials.refresh(Request())
        except RefreshError as error:
            raise NotConfiguredError("Google sign-in expired; run `engram login`") from error
    headers = {"Authorization": f"Bearer {credentials.token}"}
    return httpx.Client(base_url=_API, headers=headers, timeout=60)
