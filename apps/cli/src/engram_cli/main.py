"""Entry point for the `engram` command."""

from contextlib import closing
from pathlib import Path
from typing import Annotated

import typer

import engram_adapters
from engram_adapters import gdocs
from engram_core import db
from engram_core.errors import NotConfiguredError

app = typer.Typer(help="The attic for the mind.", no_args_is_help=True)

DEFAULT_DB = Path.home() / ".engram" / "engram.db"

DbPath = Annotated[Path, typer.Option("--db", envvar="ENGRAM_DB", help="The SQLite database file.")]


@app.command()
def sync(db_path: DbPath = DEFAULT_DB) -> None:
    """Pull items from every source that is set up. Safe to rerun."""
    failed = False
    with closing(db.connect(db_path)) as conn:
        for adapter in engram_adapters.ADAPTERS:
            since = db.latest_capture(conn, adapter.source)
            try:
                changed = db.upsert_items(conn, adapter.fetch(since))
            except NotConfiguredError as reason:
                typer.echo(f"{adapter.source}: skipped ({reason})")
            except Exception as error:
                # One source failing (a network error, say) must not stop the others.
                failed = True
                typer.echo(f"{adapter.source}: failed ({error})")
            else:
                typer.echo(f"{adapter.source}: {changed} new or changed")
    if failed:
        raise typer.Exit(1)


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
    limit: Annotated[int, typer.Option(help="The most results to show.")] = 10,
    db_path: DbPath = DEFAULT_DB,
) -> None:
    """Find items whose text contains every word of QUERY."""
    with closing(db.connect(db_path)) as conn:
        for item in db.search(conn, query, limit):
            preview = " ".join(item.text.split())[:80]
            typer.echo(f"{item.source}\t{item.url or '-'}\t{preview}")
