"""Schedule reviews with FSRS: default parameters, 90% target retention, pass or fail."""

import sqlite3
from datetime import datetime

from fsrs import Card, Rating, Scheduler

from engram.core import cards
from engram.core.models import Chunk

_scheduler = Scheduler(desired_retention=0.9)


def grade(conn: sqlite3.Connection, chunk: Chunk, *, remembered: bool, now: datetime) -> datetime:
    """Record one review of a chunk and return when it is next due.

    Raises ChunkGoneError, recording nothing, when the chunk's item changed while the
    question was open.
    """
    stored = cards.state(conn, chunk.id)
    card = Card.from_json(stored) if stored else Card()
    card, log = _scheduler.review_card(card, Rating.Good if remembered else Rating.Again, now)
    cards.record(
        conn, chunk.id, state=card.to_json(), due=card.due, reviewed_at=now, log=log.to_json()
    )
    return card.due
