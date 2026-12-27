"""SQLite encrypted with SQLCipher, with versioned upgrades and a rollback copy.

Without a vault the database lives only in memory, so nothing private is ever stored unencrypted.
"""

import logging
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlcipher3 import dbapi2 as sqlite

from ultron.core.errors import DatabaseError
from ultron.core.files import copy_file

log = logging.getLogger(__name__)
# Combining marks must count as letters, or Bangla words would be cut apart at every vowel sign.
TOKENIZER = "unicode61 categories 'L* N* Co Mc Mn'"

MIGRATIONS: list[str] = [
    f"""
    CREATE TABLE conversations(id INTEGER PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
    CREATE TABLE messages(
        id INTEGER PRIMARY KEY, conversation INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        role TEXT NOT NULL, content TEXT NOT NULL, engine TEXT NOT NULL DEFAULT '', privacy INTEGER NOT NULL DEFAULT 0,
        created REAL NOT NULL, meta TEXT NOT NULL DEFAULT '{{}}');
    CREATE INDEX messages_by_conversation ON messages(conversation, id);
    CREATE TABLE memories(id INTEGER PRIMARY KEY, content TEXT NOT NULL, shareable INTEGER NOT NULL DEFAULT 0,
        created REAL NOT NULL, updated REAL NOT NULL);
    CREATE TABLE documents(id INTEGER PRIMARY KEY, path TEXT NOT NULL, name TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL, pages INTEGER NOT NULL, added REAL NOT NULL);
    CREATE TABLE chunks(id INTEGER PRIMARY KEY, document INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        page INTEGER NOT NULL, ordinal INTEGER NOT NULL, content TEXT NOT NULL);
    CREATE INDEX chunks_by_document ON chunks(document, ordinal);
    CREATE TABLE embeddings(chunk INTEGER NOT NULL REFERENCES chunks(id) ON DELETE CASCADE, model TEXT NOT NULL,
        vector BLOB NOT NULL, PRIMARY KEY(chunk, model));
    CREATE VIRTUAL TABLE messages_fts USING fts5(content, content='messages', content_rowid='id', tokenize="{TOKENIZER}");
    CREATE VIRTUAL TABLE chunks_fts USING fts5(content, content='chunks', content_rowid='id', tokenize="{TOKENIZER}");
    INSERT INTO messages_fts(messages_fts, rank) VALUES('secure-delete', 1);
    INSERT INTO chunks_fts(chunks_fts, rank) VALUES('secure-delete', 1);
    CREATE TRIGGER messages_ai AFTER INSERT ON messages BEGIN
        INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content); END;
    CREATE TRIGGER messages_ad AFTER DELETE ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, content) VALUES('delete', old.id, old.content); END;
    CREATE TRIGGER messages_au AFTER UPDATE OF content ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, content) VALUES('delete', old.id, old.content);
        INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content); END;
    CREATE TRIGGER chunks_ai AFTER INSERT ON chunks BEGIN
        INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content); END;
    CREATE TRIGGER chunks_ad AFTER DELETE ON chunks BEGIN
        INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES('delete', old.id, old.content); END;
    CREATE TABLE grants(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL, label TEXT NOT NULL,
        created REAL NOT NULL, UNIQUE(kind, target));
    CREATE TABLE aliases(name TEXT PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL, created REAL NOT NULL);
    CREATE TABLE audit(id INTEGER PRIMARY KEY, created REAL NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL,
        level INTEGER NOT NULL, decision TEXT NOT NULL, outcome TEXT NOT NULL, mac TEXT NOT NULL);
    CREATE TABLE ledger(id INTEGER PRIMARY KEY, created REAL NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
        kind TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL);
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    """
    CREATE TABLE workflows(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, plan TEXT NOT NULL, created REAL NOT NULL);
    CREATE INDEX ledger_by_time ON ledger(created);
    CREATE INDEX audit_by_time ON audit(created);
    """,
]


class Database:
    def __init__(self, path: Path | None, key: bytes | None, *, migrations: Sequence[str] | None = None) -> None:
        if path is not None and (key is None or len(key) != 32):
            raise DatabaseError(detail="a stored database needs a 32-byte key")
        self.path = path
        self._key = key
        self._migrations = list(MIGRATIONS if migrations is None else migrations)
        self._lock = threading.RLock()
        self._depth = 0
        self._db: Any = None
        self._open()

    @property
    def in_memory(self) -> bool:
        return self.path is None

    def _connect(self) -> Any:
        try:
            db = sqlite.connect(str(self.path) if self.path else ":memory:", check_same_thread=False, isolation_level=None)
            db.execute("PRAGMA cipher_log_level = NONE")
            if self._key is not None and self.path is not None:
                db.execute(f"PRAGMA key = \"x'{self._key.hex()}'\"")
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA temp_store = MEMORY")
            db.execute("PRAGMA secure_delete = ON")
            # A plain rollback journal with full flushing is the safest choice for a removable drive.
            db.execute("PRAGMA journal_mode = DELETE")
            db.execute("PRAGMA synchronous = FULL")
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
            db.row_factory = sqlite.Row
            return db
        except sqlite.DatabaseError as exc:
            raise DatabaseError(detail=type(exc).__name__ + ": " + str(exc)) from exc

    def _open(self) -> None:
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = self._connect()
        version = int(self._db.execute("PRAGMA user_version").fetchone()[0])
        target = len(self._migrations)
        if version > target:
            self.close()
            raise DatabaseError("My database was made by a newer version of me, Sir. Please use that version; nothing was changed.")
        if version < target:
            self._upgrade(version, target)

    def _upgrade(self, version: int, target: int) -> None:
        copy: Path | None = None
        if self.path is not None and version > 0:
            copy = self.path.with_name(f"{self.path.name}.before-v{target}")
            copy_file(self.path, copy)
        try:
            for number in range(version, target):
                self._db.executescript(f"BEGIN IMMEDIATE;\n{self._migrations[number]}\nPRAGMA user_version = {number + 1};\nCOMMIT;")
        except sqlite.Error as exc:
            log.error("upgrade to version %s failed: %s", target, exc)
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            self.close()
            if copy is not None and self.path is not None:
                copy_file(copy, self.path)
            raise DatabaseError("I could not upgrade my database, Sir, so I put the old one back.", detail=str(exc)) from exc

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        with self._lock:
            if self._db is None:
                raise DatabaseError(detail="database closed")
            outer = self._depth == 0
            if outer:
                self._db.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield self._db
            except BaseException:
                self._depth -= 1
                if outer and self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
            self._depth -= 1
            if outer:
                self._db.execute("COMMIT")

    def execute(self, sql: str, args: Sequence[Any] = ()) -> int:
        """Run one change. Returns the new row id for inserts."""
        with self.transaction() as db:
            return int(db.execute(sql, tuple(args)).lastrowid or 0)

    def query(self, sql: str, args: Sequence[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            if self._db is None:
                raise DatabaseError(detail="database closed")
            return [dict(row) for row in self._db.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Sequence[Any] = ()) -> dict[str, Any] | None:
        rows = self.query(sql, args)
        return rows[0] if rows else None

    def healthy(self) -> bool:
        try:
            if self.path is not None and self.query("PRAGMA cipher_integrity_check"):
                return False
            rows = self.query("PRAGMA integrity_check")
            return bool(rows) and next(iter(rows[0].values())) == "ok"
        except sqlite.Error, DatabaseError:
            return False

    def copy_to(self, target: Path) -> None:
        """Consistent copy of the encrypted file while ULTRON is running."""
        if self.path is None:
            raise DatabaseError(detail="nothing stored on disk")
        with self.transaction():
            copy_file(self.path, target)

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None
