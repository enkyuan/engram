"""Entry point for the `engram` command."""

import json
import sqlite3
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Annotated

import typer
import watchfiles

from engram import adapters
from engram.adapters import gdocs, pond
from engram.core import cards, chunks, db
from engram.core.errors import ChunkGoneError, NotConfiguredError
from engram.core.models import Scope
from engram.pipeline import embed, rerank
from engram.pipeline.chunk import chunk_new
from engram.pipeline.digest import render
from engram.pipeline.review import grade
from engram.pipeline.search import search as find

app = typer.Typer(help="The attic for the mind.", no_args_is_help=True)

HOME = Path.home() / ".engram"

DbPath = Annotated[Path, typer.Option("--db", envvar="ENGRAM_DB", help="The SQLite database file.")]
GoalsPath = Annotated[
    Path, typer.Option("--goals", envvar="ENGRAM_GOALS", help="The file that lists your goals.")
]


@app.command()
def sync(db_path: DbPath = HOME / "engram.db", goals: GoalsPath = HOME / "goals.md") -> None:
    """Pull new items, cut them into chunks and index the chunks. Safe to rerun."""
    with closing(db.connect(db_path)) as conn:
        succeeded = _sync(conn, goals)
    if not succeeded:
        raise typer.Exit(1)


@app.command()
def watch(
    every: Annotated[int, typer.Option(help="Also sync this often, in minutes.")] = 30,
    db_path: DbPath = HOME / "engram.db",
    goals: GoalsPath = HOME / "goals.md",
) -> None:
    """Sync now, then every EVERY minutes, and at once when the Pond library changes."""
    with closing(db.connect(db_path)) as conn:
        _sync(conn, goals)
        for _ in _changes(pond.library_path(), every):
            _sync(conn, goals)


@app.command()
def login() -> None:
    """Sign in to Google, once, so Google Docs can be synced."""
    try:
        gdocs.login()
    except NotConfiguredError as reason:
        typer.echo(f"Cannot sign in: {reason}")
        raise typer.Exit(1) from reason
    typer.echo("Signed in to Google.")


@app.command()
def search(
    query: str,
    reranked: Annotated[
        bool,
        typer.Option("--rerank", help="Have a local model read the results: slower, more exact."),
    ] = False,
    source: Annotated[str | None, typer.Option(help="Only items from this source.")] = None,
    days: Annotated[int | None, typer.Option(help="Only items captured in the last DAYS.")] = None,
    goal: Annotated[str | None, typer.Option(help="Only items that serve this goal.")] = None,
    limit: Annotated[int, typer.Option(ge=1, help="The most results to show.")] = 10,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print one JSON document, for another program.")
    ] = False,
    db_path: DbPath = HOME / "engram.db",
) -> None:
    """Find the items that best match QUERY, by its words and by its meaning."""
    since = datetime.now(UTC) - timedelta(days=days) if days is not None else None
    reranker = rerank.CrossEncoder() if reranked else None
    with closing(db.connect(db_path)) as conn:
        found = find(
            conn,
            query,
            embedder=embed.Blink(),
            reranker=reranker,
            scope=Scope(source, since, goal),
            limit=limit,
        )
    if as_json:
        hits = [
            {
                "source": hit.item.source,
                "url": hit.item.url,
                "captured_at": hit.item.captured_at.isoformat(),
                "excerpt": hit.excerpt,
            }
            for hit in found.hits
        ]
        typer.echo(json.dumps({"hits": hits, "skipped": found.skipped}))
        return
    for step in found.skipped:
        typer.echo(f"Left out: {step}", err=True)
    for hit in found.hits:
        typer.echo(f"{hit.item.source}\t{hit.item.url or '-'}\t{hit.excerpt}")


@app.command()
def digest(
    days: Annotated[int, typer.Option(help="How many days back to cover.")] = 7,
    vault: Annotated[
        Path | None,
        typer.Option(envvar="ENGRAM_VAULT", help="Write into this folder's digests/ instead."),
    ] = None,
    db_path: DbPath = HOME / "engram.db",
) -> None:
    """Print the chunks of the last DAYS days as Markdown, grouped by goal."""
    until = datetime.now().astimezone()
    since = until - timedelta(days=days)
    with closing(db.connect(db_path)) as conn:
        page = render(chunks.created_since(conn, since), since.date(), until.date())
    if vault is None:
        typer.echo(page)
        return
    path = vault / "digests" / f"{until.date().isoformat()}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written beside the page and then moved over it, so a failed write cannot leave half
    # a page, and a link planted at the page's path is replaced, not written through.
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
    ) as draft:
        draft.write(page)
    Path(draft.name).replace(path)
    typer.echo(f"Wrote {path}")


@app.command()
def review(
    limit: Annotated[int, typer.Option(help="The most chunks to review now.")] = 20,
    db_path: DbPath = HOME / "engram.db",
) -> None:
    """Answer the questions that are due, then say whether you remembered each."""
    with closing(db.connect(db_path)) as conn:
        due = cards.due(conn, datetime.now(UTC))[:limit]
        if not due:
            typer.echo("Nothing is due.")
            return
        for number, chunk in enumerate(due, start=1):
            typer.echo(f"\n[{number}/{len(due)}] {chunk.question}")
            typer.prompt("Press Enter for the answer", default="", show_default=False)
            typer.echo(f"{chunk.title}\n{chunk.gist}\n{chunk.item.url or chunk.item.source}")
            remembered = typer.confirm("Did you remember it?")
            try:
                next_due = grade(conn, chunk, remembered=remembered, now=datetime.now(UTC))
            except ChunkGoneError:
                typer.echo("Not recorded: this item has changed and will be cut again.")
                continue
            typer.echo(f"Next review: {next_due.astimezone():%Y-%m-%d %H:%M}")


def _changes(library: Path, minutes: int) -> Iterator[object]:
    """Yield every `minutes` minutes, and at once when the Pond library changes."""
    while not library.is_dir():  # no library yet, so there is only the clock to go by
        time.sleep(minutes * 60)
        yield None
    yield from watchfiles.watch(library, rust_timeout=minutes * 60_000, yield_on_timeout=True)


def _sync(conn: sqlite3.Connection, goals: Path) -> bool:
    """Run every stage in order. Return False if any of them failed."""
    embedder = embed.Blink()  # loaded by the first stage that has work for it
    stages: list[tuple[str, Callable[[], str]]] = [
        *((adapter.source, partial(_pull, conn, adapter)) for adapter in adapters.ADAPTERS),
        ("chunks", lambda: f"{chunk_new(conn, goals, embedder)} new"),
        ("vectors", lambda: f"{embed.embed_new(conn, embedder)} new"),
    ]
    results = [_stage(name, run) for name, run in stages]  # every stage, even after a failure
    return all(results)


def _stage(name: str, run: Callable[[], str]) -> bool:
    """Run one stage and report it. A stage that is not set up is skipped, not a failure."""
    try:
        typer.echo(f"{name}: {run()}")
    except NotConfiguredError as reason:
        typer.echo(f"{name}: skipped ({reason})")
    except Exception as error:
        # One stage failing (a network error, say) must not stop the others.
        typer.echo(f"{name}: failed ({error})")
        return False
    return True


def _pull(conn: sqlite3.Connection, adapter: adapters.Adapter) -> str:
    since = db.latest_capture(conn, adapter.source)
    return f"{db.upsert_items(conn, adapter.fetch(since))} new or changed"
