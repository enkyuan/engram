"""One ranked list from two searches, by word and by meaning, optionally reranked."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from engram_core import chunks, db
from engram_core.errors import NotConfiguredError
from engram_core.models import EVERYTHING, Hit, Scope
from engram_pipeline.embed import Embedder
from engram_pipeline.rerank import Reranker

POOL = 50  # how many results each search offers
RERANK_POOL = 30  # how many merged results the reranker reads
RRF_K = 60  # the usual constant: the larger it is, the less a result's rank counts

# With blink-8M, a query scored up to 0.25 against chunks that had nothing to do with it
# and from 0.44 against the chunk it was about.
MIN_LIKENESS = 0.3


@dataclass(frozen=True, slots=True)
class Found:
    """What a search returned, and the steps it had to leave out, each with its reason."""

    hits: list[Hit]
    skipped: list[str]


def search(
    conn: sqlite3.Connection,
    query: str,
    *,
    embedder: Embedder,
    reranker: Reranker | None = None,
    scope: Scope = EVERYTHING,
    limit: int = 10,
) -> Found:
    """Return the items in `scope` that best match `query`, best first.

    Items are found by their words (BM25) and by the meaning of their chunks, and the
    two lists are merged. A reranker, if given, then reads the best of the merged list,
    puts it in its own order and drops what it judges not to answer the query. A model
    that cannot be loaded costs its step, not the search.
    """
    if not query.strip():
        return Found([], [])
    skipped = []
    rankings = [db.search(conn, query, POOL, scope)]
    try:
        [vector] = embedder.encode([query])
    except NotConfiguredError as reason:
        skipped.append(f"search by meaning ({reason})")
    else:
        near = chunks.nearest(conn, vector, POOL, scope, MIN_LIKENESS)
        rankings.append([Hit(chunk.item, f"{chunk.title} {chunk.gist}".rstrip()) for chunk in near])
    hits = _fuse(rankings)
    if reranker is not None:
        try:
            hits = _rerank(query, hits[:RERANK_POOL], reranker)
        except NotConfiguredError as reason:
            skipped.append(f"reranking ({reason})")
    return Found(hits[:limit], skipped)


def _fuse(rankings: Sequence[Sequence[Hit]]) -> list[Hit]:
    """Merge rankings by reciprocal rank fusion.

    An item scores 1 / (RRF_K + its rank) in every ranking it is in, so being found both
    ways beats being found one way. Each item is kept once, with the first excerpt seen.
    """
    scores: dict[str, float] = {}
    kept: dict[str, Hit] = {}
    for ranking in rankings:
        best = {}
        for hit in ranking:  # an item found through several chunks counts at its best rank
            best.setdefault(hit.item.id, hit)
        for rank, (item_id, hit) in enumerate(best.items(), start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1 / (RRF_K + rank)
            kept.setdefault(item_id, hit)
    return sorted(kept.values(), key=lambda hit: scores[hit.item.id], reverse=True)


def _rerank(query: str, hits: list[Hit], reranker: Reranker) -> list[Hit]:
    scores = reranker.score(query, [hit.excerpt for hit in hits])
    ranked = sorted(zip(scores, hits, strict=True), key=lambda pair: pair[0], reverse=True)
    return [hit for score, hit in ranked if score > 0]
