import json
import sqlite3
from contextlib import contextmanager
from .contracts import encode, envelope, unpack

class Store:
    def __init__(self, path):
        self.connection = sqlite3.connect(str(path), timeout=5, isolation_level=None)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA busy_timeout=5000")
        self.connection.execute("CREATE TABLE IF NOT EXISTS checkpoint (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, payload TEXT NOT NULL)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS commits (revision INTEGER PRIMARY KEY, action TEXT NOT NULL, digest TEXT NOT NULL)")

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @contextmanager
    def transaction(self):
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield self
            self.connection.execute("COMMIT")
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise

    def load(self):
        row = self.connection.execute("SELECT revision,payload FROM checkpoint WHERE id=1").fetchone()
        if row is None:
            return -1, None
        revision, state = unpack(json.loads(row[1]))
        if revision != row[0]:
            raise ValueError("checkpoint header mismatch")
        return revision, state

    def save(self, expected, state, action):
        current, _ = self.load()
        if current != expected:
            raise ValueError("stale checkpoint revision")
        revision = current + 1
        wrapped = envelope(revision, state)
        payload = encode(wrapped)
        self.connection.execute("INSERT INTO checkpoint VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload", (revision, payload))
        self.connection.execute("INSERT INTO commits VALUES(?,?,?)", (revision, action, wrapped["checksum"]))
        return revision

    def history(self):
        rows = self.connection.execute("SELECT revision,action,digest FROM commits ORDER BY revision").fetchall()
        return [dict(zip(("revision", "action", "digest"), row)) for row in rows]

    def backup(self):
        revision, state = self.load()
        if state is None:
            raise ValueError("empty database")
        return envelope(revision, state)

    def integrity(self):
        status = self.connection.execute("PRAGMA quick_check").fetchone()[0]
        revision, state = self.load()
        return {"sqlite": status, "revision": revision, "initialized": state is not None}
