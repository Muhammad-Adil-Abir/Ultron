"""Record of sensitive actions. Each entry is sealed to the one before it, so edits can be detected."""

import hashlib
import hmac
import json
import time
from typing import Any

from ultron.core.redact import redact
from ultron.data.database import Database

START = "start"


class AuditLog:
    def __init__(self, db: Database, key: bytes) -> None:
        self.db = db
        self._key = key

    def _seal(self, previous: str, created: float, fields: list[Any]) -> str:
        body = json.dumps([previous, repr(created), *fields], ensure_ascii=False).encode("utf-8")
        return hmac.new(self._key, body, hashlib.sha256).hexdigest()

    def record(self, action: str, target: str, *, level: int, decision: str, outcome: str) -> int:
        created = time.time()
        fields: list[Any] = [redact(action)[:80], redact(target)[:400], int(level), decision[:40], redact(outcome)[:200]]
        with self.db.transaction():
            last = self.db.one("SELECT mac FROM audit ORDER BY id DESC LIMIT 1")
            previous = last["mac"] if last else self._anchor()
            mac = self._seal(previous, created, fields)
            row = self.db.execute(
                "INSERT INTO audit(created, action, target, level, decision, outcome, mac) VALUES(?,?,?,?,?,?,?)", (created, *fields, mac)
            )
            self.db.execute(
                "INSERT INTO meta(key, value) VALUES('audit_last', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (mac,)
            )
        return row

    def _anchor(self) -> str:
        row = self.db.one("SELECT value FROM meta WHERE key='audit_anchor'")
        return row["value"] if row else START

    def verify(self) -> bool:
        """True when no entry was changed, removed or reordered."""
        previous = self._anchor()
        for row in self.db.query("SELECT * FROM audit ORDER BY id"):
            fields = [row["action"], row["target"], row["level"], row["decision"], row["outcome"]]
            if not hmac.compare_digest(self._seal(previous, row["created"], fields), row["mac"]):
                return False
            previous = row["mac"]
        last = self.db.one("SELECT value FROM meta WHERE key='audit_last'")
        return last is None or last["value"] == previous

    def recent(self, limit: int = 300) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))

    def purge(self, keep_days: int) -> int:
        """Drop old entries and move the anchor, so the remaining chain still verifies."""
        limit = time.time() - keep_days * 86400
        with self.db.transaction():
            old = self.db.query("SELECT id, mac FROM audit WHERE created < ? ORDER BY id", (limit,))
            if not old:
                return 0
            self.db.execute(
                "INSERT INTO meta(key, value) VALUES('audit_anchor', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (old[-1]["mac"],),
            )
            self.db.execute("DELETE FROM audit WHERE id <= ?", (old[-1]["id"],))
        return len(old)
