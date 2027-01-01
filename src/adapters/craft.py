"""Craft: reads documents through a Craft API connection.

Create one in Craft under Connections > New API Connection, choose the documents
it may see, and copy its URL into ENGRAM_CRAFT_URL. If you switch the connection
to API-key access, put the key in ENGRAM_CRAFT_KEY.
"""

import os
import time
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

import httpx

from engram.adapters.base import setting
from engram.core.errors import NotConfiguredError
from engram.core.models import Item

_ATTEMPTS = 5
_DEFAULT_WAIT = 10.0  # seconds, when Craft limits us without saying for how long


class CraftError(Exception):
    """Craft refused a request. The message never includes the connection URL."""


class Craft:
    source = "craft"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        if self._client:
            yield from self._documents(self._client, since)
        else:
            with _connect() as client:
                yield from self._documents(client, since)

    def _documents(self, client: httpx.Client, since: datetime | None) -> Iterable[Item]:
        # Listing without a location includes the trash, so find out what is in it first.
        trashed = {doc["id"] for doc in _get(client, "/documents", {"location": "trash"})["items"]}
        query = {"fetchMetadata": "true"}
        if since:
            # The filter takes a day; start one early so a time zone cannot hide an edit.
            query["lastModifiedDateGte"] = (since - timedelta(days=1)).date().isoformat()
        for doc in _get(client, "/documents", query)["items"]:
            if doc["id"] in trashed:
                continue
            text = _markdown(_get(client, "/blocks", {"id": doc["id"], "maxDepth": "-1"}))
            if text:
                yield Item.capture(
                    source=self.source,
                    url=doc.get("clickableLink") or f"craftdocs://open?blockId={doc['id']}",
                    text=text,
                    captured_at=_modified(doc),
                    method="api",
                )


def _connect() -> httpx.Client:
    headers = {"User-Agent": "engram"}
    if key := os.environ.get("ENGRAM_CRAFT_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    url = setting("ENGRAM_CRAFT_URL")
    if not url.startswith("https://"):
        # The link in the URL, and the key if there is one, must not travel in the clear.
        raise NotConfiguredError("ENGRAM_CRAFT_URL must start with https://")
    return httpx.Client(base_url=url, headers=headers, timeout=30)


def _get(client: httpx.Client, path: str, query: dict[str, str]) -> dict:
    """GET a JSON document, waiting out Craft's rate limit (about 100 requests a minute)."""
    for _ in range(_ATTEMPTS):
        response = client.get(path, params=query)
        if response.status_code != httpx.codes.TOO_MANY_REQUESTS:
            break
        time.sleep(_retry_after(response))
    if response.is_error:
        # Not raise_for_status(): its message carries the connection URL, which is a secret.
        raise CraftError(f"Craft answered {response.status_code} for {path}")
    return response.json()


def _retry_after(response: httpx.Response) -> float:
    try:
        return float(response.headers.get("Retry-After", _DEFAULT_WAIT))
    except ValueError:  # a date rather than a number of seconds
        return _DEFAULT_WAIT


def _markdown(block: dict) -> str:
    """Flatten a block tree to text: each block's markdown, parents before children."""
    parts = [block.get("markdown", ""), *map(_markdown, block.get("content", []))]
    return "\n".join(part for part in parts if part)


def _modified(doc: dict) -> datetime:
    modified = doc.get("lastModifiedAt")
    return datetime.fromisoformat(modified) if modified else datetime.now(UTC)
