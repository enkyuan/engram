"""Write recent chunks up as one Markdown page, grouped by the goal each serves."""

from collections.abc import Sequence
from datetime import date

from engram_core.models import Chunk

NO_GOAL = "No goal"


def render(chunks: Sequence[Chunk], since: date, until: date) -> str:
    """Return the digest as Markdown. Goals appear in the order their first chunk was made."""
    lines = [f"# Digest: {since.isoformat()} to {until.isoformat()}", ""]
    if not chunks:
        return "\n".join([*lines, "Nothing new in this period.", ""])

    by_goal: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_goal.setdefault(chunk.goal or NO_GOAL, []).append(chunk)
    # Chunks tied to no goal go last: they are the ones to question keeping at all.
    for goal in sorted(by_goal, key=lambda goal: goal == NO_GOAL):
        lines += [f"## {goal}", ""]
        for chunk in by_goal[goal]:
            lines += _entry(chunk)
    return "\n".join(lines)


def _entry(chunk: Chunk) -> list[str]:
    item = chunk.item
    saved = item.captured_at.date().isoformat()
    source = f"[{item.source}]({item.url})" if item.url else item.source
    lines = [f"### {chunk.title}", "", chunk.gist, ""]
    if chunk.why:
        lines += [f"- Why: {chunk.why}"]
    if chunk.question:
        lines += [f"- Recall: {chunk.question}"]
    return [*lines, f"- Source: {source}, saved {saved}", ""]
