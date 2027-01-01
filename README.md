# engram

The attic for the mind.

engram is a local knowledge store. It pulls what you read and write (bookmarks, notes, documents, transcripts) out of the apps they live in and into one SQLite file on your machine, where it is deduplicated, versioned and searchable.

## Why

What you save ends up scattered across a dozen apps, each with its own search and none with the others' content. engram gives every source the same shape and one place to live, so you can find a thought again without remembering where you saved it.

Three ideas hold it together:

- **One shape.** Each source is read by a small adapter that emits the same `Item`: the text, where it came from, and when.
- **One store.** Items land in a single SQLite database. Seeing the same thing twice in a source gives one item. When content changes, the new text replaces the old and the old version is kept.
- **Safe to rerun.** Syncing twice changes nothing, so it can run on a schedule.

## Status

Early. The store, search and the source adapters below work and are tested. The adapters are tested against sample data shaped like each source's real output, not yet against live accounts.

Planned, in order: chunks tied to your goals; semantic search; digests; spaced-repetition reviews.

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

Pull from every source that is set up:

```bash
uv run engram sync
```

```
pond: 212 new or changed
safari-tabs: 14 new or changed
craft: skipped (set ENGRAM_CRAFT_URL)
```

A source that is not set up is skipped, and the line says what it needs. Syncing again only stores what changed.

Search everything you have stored. A result must contain every word of the query:

```bash
uv run engram search "spaced repetition"
```

```
pond	https://x.com/someone/status/1234567890	Spaced repetition works because forgetting is predictable.
```

Each result is the source, the URL and the start of the text, separated by tabs.

The database lives at `~/.engram/engram.db`. Set `ENGRAM_DB` or pass `--db` to put it elsewhere.

## Sources

| Source | What it reads | Setup |
|---|---|---|
| `pond` | Saves in your [Pond](https://github.com/raphaelsalaja/pond) library, including synced X bookmarks | None if the library is at `~/Pond/My Pond.pond`; otherwise set `ENGRAM_POND_LIBRARY` |
| `safari-tabs` | Tabs open in Safari on this Mac | Allow your terminal to control Safari when macOS asks |
| `safari-reading-list` | Safari's Reading List | Give your terminal Full Disk Access |
| `safari-icloud-tabs` | Safari tabs open on your other devices | Give your terminal Full Disk Access |
| `craft` | Documents shared through a Craft API connection | Set `ENGRAM_CRAFT_URL`, and `ENGRAM_CRAFT_KEY` if the connection uses an API key |
| `google-docs` | Google Docs in one Drive folder, as Markdown | See below |

For Google Docs, enable the Drive API in Google Cloud and create an OAuth client of type "Desktop app". Save its JSON file as `~/.engram/google-client.json`, set `ENGRAM_GDOCS_FOLDER` to the folder's id, then sign in once:

```bash
uv run engram login
```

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

    def fetch(self, since: datetime | None) -> Iterable[Item]:
        for path in self.folder.glob("*.md"):
            yield Item.capture(
                source=self.source,
                url=path.as_uri(),
                text=path.read_text(encoding="utf-8"),
                captured_at=datetime.fromtimestamp(path.stat().st_mtime, UTC),
                method="folder",
            )
```

Register it in `packages/adapters/src/engram_adapters/__init__.py`: import `Path` and `Notes` there, then add `Notes(Path.home() / "notes")` to `ADAPTERS`.

`Item.capture` works out the item's id and content hash, so every source is deduplicated the same way. `fetch` can yield everything each time; the store skips what it has already seen. `since` is when this source's newest stored item was captured, for sources that can ask for changes only. Raise `NotConfiguredError` (from `engram_core.errors`) when a source is not set up, and `sync` will report it and move on.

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
