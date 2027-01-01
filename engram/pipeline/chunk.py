"""Cut items into chunks on this machine, each tied to one of your goals where it fits.

Nothing here writes text. An item is split where its structure breaks (headings,
paragraphs, sentences). Each piece is titled by its opening sentence, and keeps the
few other sentences that are closest in meaning to the piece as a whole.
"""

import hashlib
import re
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from chonkie import RecursiveChunker, Tokenizer

from engram.core import chunks
from engram.core.errors import NotConfiguredError
from engram.core.models import Chunk, Item
from engram.pipeline.embed import Embedder, cosine

# Shorter text, such as a bare tab title, holds too little to be worth a chunk.
MIN_CHARS = 100
# A piece is about a long paragraph: one idea, short enough to reread at a glance.
PIECE_CHARS = 1200
GIST_SENTENCES = 2
# A heading or a list stub is a label, not a claim, so it cannot be a title.
MIN_SENTENCE_WORDS = 4
# How alike a piece and a goal must be before the piece counts as serving that goal.
# With blink-8M, unrelated text scored up to 0.14 against a goal and related text from 0.21.
GOAL_MATCH = 0.2
BLANK = "_____"

_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n+")
_MARKUP = "#>*-+ \t"
_WORD = re.compile(r"[^\W\d_]{4,}")


def chunk_new(conn: sqlite3.Connection, goals_file: Path, embedder: Embedder) -> int:
    """Cut every item not yet cut. Return how many chunks were made."""
    try:
        lines = goals_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    goals = [goal for line in lines if (goal := line.strip(_MARKUP))]
    if not goals:
        raise NotConfiguredError(f"write your goals in {goals_file}, one per line")

    waiting = chunks.unchunked_items(conn, MIN_CHARS)
    if not waiting:
        return 0
    goal_vectors = embedder.encode(goals)
    # Sizes are counted in characters, so splitting needs no tokenizer download.
    split = RecursiveChunker(Tokenizer.characters(), chunk_size=PIECE_CHARS)

    made = 0
    for item in waiting:
        now = datetime.now(UTC)
        pieces = [
            text for piece in split(item.text) if len(text := piece.text.strip()) >= MIN_CHARS
        ]
        cut = [
            _to_chunk(item, number, piece, goals, goal_vectors, embedder, now)
            for number, piece in enumerate(pieces)
        ]
        if chunks.save_chunks(conn, item, cut):
            made += len(cut)
    return made


def _to_chunk(
    item: Item,
    number: int,
    piece: str,
    goals: Sequence[str],
    goal_vectors: Sequence[Sequence[float]],
    embedder: Embedder,
    now: datetime,
) -> Chunk:
    # A piece opens with what it is about, so its first sentence is the title.
    title, *rest = _sentences(piece)
    whole, *parts = embedder.encode([piece, *rest])
    # Of the other sentences, those closest to the piece as a whole say the most of it.
    central = sorted(range(len(rest)), key=lambda n: cosine(parts[n], whole), reverse=True)

    goal, likeness = max(
        ((goal, cosine(whole, vector)) for goal, vector in zip(goals, goal_vectors, strict=True)),
        key=lambda pair: pair[1],
    )
    serves_a_goal = likeness >= GOAL_MATCH

    key = f"{item.id}\n{item.content_hash}\n{number}"
    return Chunk(
        id=hashlib.sha256(key.encode()).hexdigest()[:16],
        item=item,
        title=title,
        gist=" ".join(rest[n] for n in sorted(central[:GIST_SENTENCES])),
        goal=goal if serves_a_goal else None,
        # Only what serves a goal is worth memorising, so only that gets a question.
        question=_with_a_blank(title, embedder) if serves_a_goal else None,
        created_at=now,
    )


def _sentences(piece: str) -> list[str]:
    """Return the piece's full sentences, or the piece as one sentence if it has none."""
    parts = (part.strip(_MARKUP) for part in _SENTENCE_BREAK.split(piece))
    return [part for part in parts if len(part.split()) >= MIN_SENTENCE_WORDS] or [
        " ".join(piece.split())
    ]


def _with_a_blank(sentence: str, embedder: Embedder) -> str | None:
    """Blank out the word the sentence leans on most: the one whose loss changes it most."""
    words = list(_WORD.finditer(sentence))
    if not words:
        return None
    whole, *without = embedder.encode(
        [sentence, *(sentence[: word.start()] + sentence[word.end() :] for word in words)]
    )
    key = min(zip(words, without, strict=True), key=lambda pair: cosine(whole, pair[1]))[0]
    return sentence[: key.start()] + BLANK + sentence[key.end() :]
