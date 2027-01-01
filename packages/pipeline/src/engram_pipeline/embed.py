"""Turn chunks into vectors on this machine, and find chunks by meaning."""

import sqlite3
from collections.abc import Sequence
from typing import Protocol

from engram_core import chunks
from engram_core.errors import NotConfiguredError
from engram_core.models import Chunk

MODEL = "BAAI/bge-small-en-v1.5"  # 384 dimensions, matching the chunk_vectors table


class Embedder(Protocol):
    def passages(self, texts: Sequence[str]) -> list[list[float]]: ...

    def query(self, text: str) -> list[float]: ...


class BgeSmall:
    """bge-small run locally. The model is downloaded once, the first time it is needed."""

    def __init__(self) -> None:
        self._model = None

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._load().embed(list(texts))]

    def query(self, text: str) -> list[float]:
        return next(iter(self._load().query_embed(text))).tolist()

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            try:
                self._model = TextEmbedding(MODEL)
            except ValueError as error:
                raise NotConfiguredError(
                    f"could not download the {MODEL} model; it needs the network once"
                ) from error
        return self._model


def embed_new(conn: sqlite3.Connection, embedder: Embedder) -> int:
    """Give every chunk without a vector one. Return how many were made."""
    waiting = chunks.unembedded(conn)
    if not waiting:
        return 0
    vectors = embedder.passages([f"{chunk.title}\n{chunk.gist}" for chunk in waiting])
    chunks.save_vectors(conn, zip((chunk.id for chunk in waiting), vectors, strict=True))
    return len(waiting)


def search(conn: sqlite3.Connection, query: str, embedder: Embedder, limit: int) -> list[Chunk]:
    """Return the chunks closest in meaning to `query`, closest first."""
    if not query.strip():
        return []
    return chunks.nearest(conn, embedder.query(query), limit)
