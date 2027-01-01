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

-- Full-text index over the current text, kept in step by triggers. Words are
-- stemmed, so "reviews" and "reviewing" both find "review".
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts
USING fts5 (text, content = 'items', content_rowid = 'pk', tokenize = 'porter unicode61');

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

-- Bite-sized ideas cut from items, each tied back to its source.
CREATE TABLE IF NOT EXISTS chunks (
    id         TEXT PRIMARY KEY,
    item_id    TEXT NOT NULL REFERENCES items (id),
    title      TEXT NOT NULL,
    gist       TEXT NOT NULL,
    goal       TEXT,
    question   TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS chunks_item ON chunks (item_id);
CREATE INDEX IF NOT EXISTS chunks_goal ON chunks (goal, item_id);

-- Every chunk beside the item it was cut from, so a chunk is always read with its source.
CREATE VIEW IF NOT EXISTS chunk_items AS
SELECT
    chunks.id AS chunk_id, chunks.title, chunks.gist, chunks.goal,
    chunks.question, chunks.created_at,
    items.id, items.source, items.url, items.content_hash, items.text,
    items.captured_at, items.method
FROM chunks
JOIN items ON items.id = chunks.item_id;

-- Items that have been cut into chunks, including those that yielded none,
-- and the content they had at the time. An item is cut once for each version of its content.
CREATE TABLE IF NOT EXISTS chunked_items (
    item_id      TEXT PRIMARY KEY REFERENCES items (id),
    content_hash TEXT NOT NULL
);

-- One embedding per chunk, for search by meaning (blink-8M has 256 dimensions).
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vectors
USING vec0 (chunk_id TEXT PRIMARY KEY, embedding FLOAT[256]);

-- Review state for chunks that have a question. A chunk with no row has never been reviewed.
CREATE TABLE IF NOT EXISTS cards (
    chunk_id TEXT PRIMARY KEY REFERENCES chunks (id),
    due      TEXT NOT NULL,
    state    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    chunk_id    TEXT NOT NULL REFERENCES chunks (id),
    reviewed_at TEXT NOT NULL,
    log         TEXT NOT NULL
);

-- Chunks describe the text they were cut from. When an item's content changes they are
-- dropped, with their vectors and review history, and the item waits to be cut again.
CREATE TRIGGER IF NOT EXISTS items_drop_stale_chunks
AFTER UPDATE OF content_hash ON items
WHEN old.content_hash != new.content_hash
BEGIN
    DELETE FROM reviews WHERE chunk_id IN (SELECT id FROM chunks WHERE item_id = old.id);
    DELETE FROM cards WHERE chunk_id IN (SELECT id FROM chunks WHERE item_id = old.id);
    DELETE FROM chunk_vectors WHERE chunk_id IN (SELECT id FROM chunks WHERE item_id = old.id);
    DELETE FROM chunks WHERE item_id = old.id;
    DELETE FROM chunked_items WHERE item_id = old.id;
END;
