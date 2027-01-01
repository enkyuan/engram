-- Applied on every connect; every statement must be safe to rerun.

-- The current version of each item.
CREATE TABLE IF NOT EXISTS items (
    pk           INTEGER PRIMARY KEY,
    id           TEXT NOT NULL UNIQUE,
    content_hash TEXT NOT NULL,
    source       TEXT NOT NULL,
    url          TEXT,
    text         TEXT NOT NULL,
    captured_at  TEXT NOT NULL,
    method       TEXT NOT NULL
);

-- Every version an item had before its content changed.
CREATE TABLE IF NOT EXISTS item_versions (
    id            TEXT NOT NULL,
    content_hash  TEXT NOT NULL,
    text          TEXT NOT NULL,
    captured_at   TEXT NOT NULL,
    superseded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS item_versions_id ON item_versions (id);

CREATE TRIGGER IF NOT EXISTS items_keep_version
BEFORE UPDATE OF content_hash ON items
BEGIN
    INSERT INTO item_versions (id, content_hash, text, captured_at)
    VALUES (old.id, old.content_hash, old.text, old.captured_at);
END;

-- Full-text index over the current text, kept in step by triggers.
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts
USING fts5 (text, content = 'items', content_rowid = 'pk');

CREATE TRIGGER IF NOT EXISTS items_fts_insert
AFTER INSERT ON items
BEGIN
    INSERT INTO items_fts (rowid, text) VALUES (new.pk, new.text);
END;

CREATE TRIGGER IF NOT EXISTS items_fts_delete
AFTER DELETE ON items
BEGIN
    INSERT INTO items_fts (items_fts, rowid, text) VALUES ('delete', old.pk, old.text);
END;

CREATE TRIGGER IF NOT EXISTS items_fts_update
AFTER UPDATE OF text ON items
BEGIN
    INSERT INTO items_fts (items_fts, rowid, text) VALUES ('delete', old.pk, old.text);
    INSERT INTO items_fts (rowid, text) VALUES (new.pk, new.text);
END;
