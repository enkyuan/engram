# engram

The attic for the mind.

engram is a local knowledge store. It pulls what you read and write (bookmarks, notes, documents, transcripts) out of the apps they live in and into one SQLite file on your machine, where it is deduplicated, versioned and searchable.

## Why

What you save ends up scattered across a dozen apps, each with its own search and none with the others' content. engram gives every source the same shape and one place to live, so you can find a thought again without remembering where you saved it.

Three ideas hold it together:

- **One shape.** Each source is read by a small adapter that emits the same `Item`: the text, where it came from, and when.
- **One store.** Items land in a single SQLite database. The same URL saved from two places is one item. When content changes, the new text replaces the old and the old version is kept.
- **Safe to rerun.** Syncing twice changes nothing, so it can run on a schedule.

## Status

Early. The store, search and the adapter contract work and are tested. No source adapters ship yet, so `engram sync` has nothing to pull until you add one (see [Adding a source](#adding-a-source)).

Planned, in order: adapters for Pond (X bookmarks), Craft and Google Docs; chunks tied to your goals; semantic search; digests; spaced-repetition reviews.

## Quick start

You need [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/enkyuan/engram
```

```bash
cd engram
```

```bash
uv sync
```

```bash
uv run engram --help
```

## Usage

Pull from every registered source:

```bash
uv run engram sync
```

```
notes: 1 new or changed
```

Search everything you have stored. A result must contain every word of the query:

```bash
uv run engram search "spaced repetition"
```

```
notes	file:///Users/you/notes/fsrs.md	# FSRS Spaced repetition schedules reviews just before you forget.
```

Each result is the source, the URL and the start of the text, separated by tabs.

The database lives at `~/.engram/engram.db`. Set `ENGRAM_DB` or pass `--db` to put it elsewhere.

## Adding a source

A source is one module in `packages/adapters/src/engram_adapters/` with a class that has a `source` name and a `fetch` method. This one reads a folder of Markdown notes:

```python
# packages/adapters/src/engram_adapters/notes.py
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from engram_core.models import Item


class Notes:
    source = "notes"

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def fetch(self) -> Iterable[Item]:
        for path in self.folder.glob("*.md"):
            yield Item.capture(
                source=self.source,
                url=path.as_uri(),
                text=path.read_text(encoding="utf-8"),
                captured_at=datetime.fromtimestamp(path.stat().st_mtime, UTC),
                method="folder",
            )
```

Register it in `packages/adapters/src/engram_adapters/__init__.py`:

```python
from pathlib import Path

from engram_adapters.notes import Notes

ADAPTERS: tuple[Adapter, ...] = (Notes(Path.home() / "notes"),)
```

`Item.capture` works out the item's id and content hash, so every source is deduplicated the same way. `fetch` can yield everything each time; the store skips what it has already seen.

## Layout

A uv workspace: `apps/` holds what you run, `packages/` holds what they share.

```
apps/
  cli/          the `engram` command
packages/
  adapters/     one module per source
  core/         the Item model, dedupe rules and the SQLite store
```

Each member keeps its code in `src/` and its tests in `tests/`.

## Development

```bash
make check
```

This runs everything CI runs: formatting and lint (ruff), types (ty), import boundaries (import-linter), file naming (ls-lint, which needs Node for `npx`) and tests (pytest). `make format` fixes what can be fixed automatically.

The checks enforce a few rules:

- Imports point one way: `engram_cli` → `engram_adapters` → `engram_core`.
- Python modules are `snake_case`; workspace members are `kebab-case`.
- Tests live in `tests/` and are named `test_*.py`. Nothing test-shaped goes in `src/`.

To add a workspace member, give it its own `pyproject.toml`, `src/` and `tests/`, then add it to `root_packages` and `layers` in the root `pyproject.toml`.
