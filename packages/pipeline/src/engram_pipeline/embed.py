"""Turn text into vectors on this machine, and find chunks by meaning."""

import math
import sqlite3
from collections.abc import Sequence
from typing import Protocol

from engram_core import chunks
from engram_core.errors import NotConfiguredError
from engram_core.models import Chunk

MODEL = "minishlab/blink-8M"  # 256 dimensions, matching the chunk_vectors table


class Embedder(Protocol):
    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


class Blink:
    """blink-8M, a static model: it looks up one vector per token, so it needs no GPU.

    The model, about 30 MB, is downloaded once, the first time it is needed.
    """

    def __init__(self) -> None:
        self._model = None

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        return self._load().encode(list(texts)).tolist()

    def _load(self):
        if self._model is None:
            from model2vec import StaticModel

            try:
                self._model = StaticModel.from_pretrained(MODEL)
            except Exception as error:
                # The loader raises whatever the download did: no network, no disk, a bad file.
                raise NotConfiguredError(
                    f"could not load the {MODEL} model ({error}); it needs the network once"
                ) from error
        return self._model


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Return how alike two vectors point, from -1 to 1. A zero vector is like nothing."""
    norms = math.hypot(*a) * math.hypot(*b)
    return sum(x * y for x, y in zip(a, b, strict=True)) / norms if norms else 0.0


def embed_new(conn: sqlite3.Connection, embedder: Embedder) -> int:
    """Give every chunk without a vector one. Return how many were made."""
    waiting = chunks.unembedded(conn)
    if not waiting:
        return 0
    vectors = embedder.encode([f"{chunk.title}\n{chunk.gist}" for chunk in waiting])
    chunks.save_vectors(conn, zip((chunk.id for chunk in waiting), vectors, strict=True))
    return len(waiting)


def search(conn: sqlite3.Connection, query: str, embedder: Embedder, limit: int) -> list[Chunk]:
    """Return the chunks closest in meaning to `query`, closest first."""
    if not query.strip():
        return []
    [vector] = embedder.encode([query])
    return chunks.nearest(conn, vector, limit)
