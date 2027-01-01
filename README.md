# engram

The attic for the mind: capture what you read and note down, keep what matters, and recall it on schedule.

Sources (X bookmarks through Pond, Craft, Google Docs, Safari, lectures, calls) each get an adapter that emits the same `Item`. Items are deduplicated and stored in one local SQLite file, where they can be searched. Chunking against your goals, embeddings, digests and FSRS reviews build on that store.

## Layout

A `uv` workspace, split the way production backends such as Midday split theirs: `apps/` holds things you run, `packages/` holds what they share.

```
apps/
  cli/                    engram-cli       the `engram` command; wires adapters to the store
    src/engram_cli/
    tests/
packages/
  adapters/               engram-adapters  one module per source, each emitting Items
    src/engram_adapters/
  core/                   engram-core      Item model, dedupe rules, SQLite store
    src/engram_core/
    tests/
pyproject.toml            workspace, ruff, ty, import-linter and pytest config
.ls-lint.yml              file and directory naming rules
Makefile                  the commands below
```

Your data stays out of the repo. The database defaults to `~/.engram/engram.db`; set `ENGRAM_DB` or pass `--db` to move it.

## Rules the tooling enforces

| Rule | Enforced by |
|---|---|
| Imports point one way: `engram_cli` → `engram_adapters` → `engram_core` | import-linter |
| Absolute imports only; every source directory is a real package | ruff (`TID252`, `INP001`) |
| Python modules are `snake_case` | ruff (`N999`), ls-lint |
| Workspace members are `kebab-case`; docs are `kebab-case` or `SCREAMING_SNAKE_CASE` | ls-lint |
| Tests live in `tests/` beside `src/`, named `test_*.py`; nothing test-shaped inside `src/` | ls-lint |
| Code is formatted, lint-clean and type-checked | ruff, ty |

## Commands

```bash
make install   # uv sync
make check     # everything CI runs: lint, types, boundaries, names, test
make format    # ruff format + autofix
```

`make names` runs ls-lint through `npx`, so it needs Node.

```bash
uv run engram sync            # pull from every registered adapter; safe to rerun
uv run engram search "fsrs"   # full-text search over stored items
```

## Adding to it

- **A source**: add `packages/adapters/src/engram_adapters/<source>.py` with a class that satisfies `Adapter`, build items with `Item.capture`, and register it in `ADAPTERS`.
- **A workspace member** (for example `packages/pipeline` for chunking, embedding and outputs): create it with its own `pyproject.toml`, `src/` and `tests/`, then add it to `root_packages` and `layers` in the root `pyproject.toml`.
