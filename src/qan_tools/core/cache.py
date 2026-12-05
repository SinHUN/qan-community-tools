"""One SQLite cache per RPC source, with durable per-block checkpoints."""

import json
import sqlite3

from qan_tools.core.errors import QanError


class Cache:
    """Use as a context manager. A file supports one writer at a time."""

    def __init__(self, path, source):
        self.db = sqlite3.connect(path)
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS blocks (
                    number INTEGER PRIMARY KEY, hash TEXT NOT NULL,
                    block TEXT NOT NULL, receipts TEXT
                );
            """)
            existing = self.get_meta("source")
            if existing is not None and existing != source:
                raise QanError(
                    "Cache belongs to another RPC URL or chain; use a different cache file"
                )
            self.set_meta("source", source)
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def get_meta(self, key):
        row = self.db.execute(
            "SELECT value FROM metadata WHERE key = ?", (key,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def set_meta(self, key, value):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO metadata VALUES (?, ?)",
                (key, json.dumps(value)),
            )

    def get_block(self, number):
        row = self.db.execute(
            "SELECT hash, block, receipts FROM blocks WHERE number = ?", (number,)
        ).fetchone()
        if row is None:
            return None
        return (
            row[0],
            json.loads(row[1]),
            json.loads(row[2]) if row[2] is not None else None,
        )

    def put_block(self, number, block_hash, block, receipts):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO blocks VALUES (?, ?, ?, ?)",
                (
                    number,
                    block_hash,
                    json.dumps(block),
                    json.dumps(receipts) if receipts is not None else None,
                ),
            )

    def invalidate_from(self, number):
        with self.db:
            self.db.execute("DELETE FROM blocks WHERE number >= ?", (number,))
