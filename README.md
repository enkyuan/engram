# engram

The attic for the mind.

engram is a local knowledge store. It pulls what you read and write (bookmarks, notes, documents, transcripts) out of the apps they live in and into one SQLite file on your machine, where it is deduplicated, versioned and searchable. It then cuts each item into chunks tied to your goals, and brings the ones worth remembering back for review on a schedule. Everything runs on your machine: no hosted model reads what you save.

## Why

What you save ends up scattered across a dozen apps, each with its own search and none with the others' content. engram gives every source the same shape and one place to live, so you can find a thought again without remembering where you saved it.

Three ideas hold it together:

- **One shape.** Each source is read by a small adapter that emits the same `Item`: the text, where it came from, and when.
- **One store.** Items land in a single SQLite database. Seeing the same thing twice in a source gives one item. When content changes, the new text replaces the old and the old version is kept.
- **Safe to rerun.** Syncing twice changes nothing, so it can run on a schedule.
- **Keep what matters.** An archive is not memory. Each item is cut into chunks: one idea each, titled by its opening sentence and tied to one of your goals where it fits. Chunks that serve a goal get a question and come back for review just before you would forget them.

## Status

Early. Everything below works and is tested, but against sample data and stand-ins: the source adapters have not yet run against live accounts, and the real models have only cut, searched and reranked a handful of sample passages.

Not built yet: the Research app, lecture and call transcripts, and one vault note per chunk.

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

### Sync

```bash
uv run engram sync
```

```
pond: 212 new or changed
safari-tabs: 14 new or changed
craft: skipped (set ENGRAM_CRAFT_URL)
chunks: 187 new
vectors: 187 new
```

`sync` pulls from every source, cuts new items into chunks, and indexes the chunks for search by meaning. A stage that is not set up is skipped, and the line says what it needs. Syncing again only does what is new.

Chunking needs your goals, in `~/.engram/goals.md`, one per line. Chunks are tied to these, so write them first.

No step writes text or calls a hosted model. Each item is split where its structure breaks (headings, paragraphs, sentences) into pieces of about a paragraph, with [chonkie](https://github.com/chonkie-inc/chonkie). A static embedding model, [blink-8M](https://github.com/MinishLab/model2vec), then does the rest for each piece:

- **Title:** the piece's opening sentence.
- **Gist:** the two other sentences closest in meaning to the piece as a whole.
- **Goal:** the goal the piece is most like, if it is like enough. Otherwise it has none.
- **Question:** for a piece that serves a goal, its title with the key word blanked out.

The goal match compares words and their meanings, not intent, so a goal works best when it names what you expect to read about: "Get better at databases: Postgres, indexes, replication" catches more than "Get better at databases".

The model is about 30 MB, is downloaded the first time it is needed, and runs on any CPU. An item is cut when it is first seen and again whenever its content changes; the new cut replaces the old chunks, so their review history starts over. Items under 100 characters (a bare tab title, say) are left as they are, and editing your goals does not change existing chunks.

To keep syncing, run `watch`. It syncs when the Pond library changes, and every 30 minutes for the other sources:

```bash
uv run engram watch
```

### Search

One ranked list, from two searches merged together: by word over everything stored, and by meaning over chunks.

```bash
uv run engram search "how do I stop forgetting what I read?"
```

```
pond	https://x.com/someone/status/1234567890	Spaced repetition works because forgetting is predictable.
```

Each result is the source, the URL and the passage that matched, separated by tabs.

- **By word** ranks with BM25. Any word of the query can match, in any of its forms ("reviews" finds "review"), and the most common words ("the", "of") are ignored.
- **By meaning** compares the query with each chunk's title and gist, and leaves out chunks that are not close.
- **Merging** favours items found both ways (reciprocal rank fusion).

Add `--rerank` to have a second local model read the best 30 results, put them in its own order and drop the ones it judges beside the point:

```bash
uv run engram search --rerank "how do I stop forgetting what I read?"
```

The reranker is [gte-reranker-modernbert-base](https://huggingface.co/Alibaba-NLP/gte-reranker-modernbert-base), a cross-encoder: it reads the query and a passage together, which is what the static model cannot do. It is slower (about a second a search on a four-core CPU) and is a 600 MB download the first time. It runs on your machine like everything else.

`--source`, `--days` and `--goal` narrow the search, and `--json` prints the results as one JSON document for another program to read.

### From a web app

`apps/web` is a minimal Laravel app that puts engram's search behind one route. It runs `engram search --json` and returns what it gets, so ranking, filters and the store stay in engram.

```bash
cd apps/web
composer setup
php artisan serve
```

```bash
curl "http://127.0.0.1:8000/api/search?q=spaced+repetition&limit=5&rerank=1"
```

```json
{"hits": [{"source": "pond", "url": "https://…", "captured_at": "2027-01-01T09:00:00+00:00", "excerpt": "Spaced repetition works because…"}], "skipped": []}
```

It takes `q`, and optionally `source`, `days`, `goal`, `limit` and `rerank`. There is no page yet, only this route. Each request starts the `engram` command, so a search takes about a second. If you moved the database, set `ENGRAM_DB` in `apps/web/.env`.

### Digest

The chunks of the last week as one Markdown page, grouped by goal:

```bash
uv run engram digest
```

Pass `--days` for another period. Pass `--vault` (or set `ENGRAM_VAULT`) to write the page into `digests/` in an Obsidian vault instead of printing it.

### Review

```bash
uv run engram review
```

It asks each question that is due, shows the answer when you press Enter, and asks whether you remembered. Reviews are scheduled with [FSRS](https://github.com/open-spaced-repetition/py-fsrs), aiming for 90% recall.

### Settings

| Variable | Default | What it sets |
|---|---|---|
| `ENGRAM_DB` | `~/.engram/engram.db` | The database file (also `--db`) |
| `ENGRAM_GOALS` | `~/.engram/goals.md` | Your goals (also `--goals`) |
| `ENGRAM_VAULT` | none | The vault `digest` writes into (also `--vault`) |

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

A source is one module in `src/adapters/` with a class that has a `source` name and a `fetch` method. This one reads a folder of Markdown notes:

```python
# src/adapters/notes.py
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from engram.core.models import Item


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

Register it in `src/adapters/__init__.py`: import `Path` and `Notes` there, then add `Notes(Path.home() / "notes")` to `ADAPTERS`.

`Item.capture` works out the item's id and content hash, so every source is deduplicated the same way. An item is identified by its URL; pass `key=` with the source's own id when it has one, so that a thing with no URL stays one item when it is edited (without either, it is identified by its text). `fetch` can yield everything each time; the store skips what it has already seen. `since` is when this source's newest stored item was captured, for sources that can ask for changes only. Raise `NotConfiguredError` (from `engram.core.errors`) when a source is not set up, and `sync` will report it and move on.

## Layout

One Python package, with its tests beside it. Its files are in `src/` and it imports as `engram` (`engram.core.db`, `engram.pipeline.search`): `.pkg/engram` is a link to `src`, which is what gives the folder its import name.

```
src/
  cli.py        the `engram` command
  adapters/     one module per source
  pipeline/     what happens after capture: chunks, vectors, search, digests, reviews
  core/         the models, dedupe rules and the SQLite store
tests/          one folder per part of the package
apps/
  web/          a Laravel app that serves engram's search as JSON (PHP, with its own tools)
pyproject.toml  dependencies and every check's settings
```

## Development

```bash
make check
```

This runs everything CI runs: formatting and lint (ruff), types (ty), import boundaries (import-linter), file naming (ls-lint, which needs Node for `npx`) and tests (pytest). `make format` fixes what can be fixed automatically.

`make web` checks the Laravel app apart, with its own tools: formatting (Pint) and tests (PHPUnit). It needs PHP 8.3 and Composer.

The checks enforce a few rules:

- Imports point one way: `engram.cli` → `engram.adapters` and `engram.pipeline` → `engram.core`. Adapters and the pipeline do not import each other.
- Python modules and their folders are `snake_case`.
- Tests live in `tests/` and are named `test_*.py`. Nothing test-shaped goes in `src/`.

To add a part to the package, give it a folder in `src/` and one in `tests/`, then add it to `layers` in `pyproject.toml`.
