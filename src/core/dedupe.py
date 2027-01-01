"""Identity rules: two captures of the same thing must get the same id and hash."""

import hashlib
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_PARAMS = frozenset({"fbclid", "gclid", "igshid", "mc_cid", "mc_eid"})


def canonical_url(url: str) -> str:
    """Reduce a URL to the form that identifies its content.

    Lowercases scheme and host, drops the fragment and tracking parameters,
    sorts what is left of the query, and strips a trailing slash.
    """
    parts = urlsplit(url.strip())
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key not in _TRACKING_PARAMS and not key.startswith("utm_")
    )
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            urlencode(query),
            "",
        )
    )


def content_hash(text: str) -> str:
    """Hash text so that whitespace and Unicode-form differences do not matter."""
    normalized = " ".join(unicodedata.normalize("NFC", text).split())
    return hashlib.sha256(normalized.encode()).hexdigest()


def item_id(source: str, url: str | None, digest: str, key: str | None = None) -> str:
    """Derive a stable id from the source and what identifies the thing within it.

    That is the canonical URL, or without one the source's own `key` for the thing, or
    without either its content. Only the last changes when the thing is edited.

    The source is part of the id because two sources capture different text for
    the same URL; sharing one row would have them overwrite each other on every sync.
    """
    identity = canonical_url(url) if url else key or digest
    return hashlib.sha256(f"{source}\n{identity}".encode()).hexdigest()[:16]
