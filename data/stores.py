"""History, approved memory and usage records."""

import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ultron.core.types import EngineKind, Message, Privacy, Usage
from ultron.data.database import Database

WORD = re.compile(r"[\w\u0980-\u09FF]+", re.UNICODE)


def match_query(text: str, *, any_word: bool = True) -> str:
    """Turn free text into a safe full-text query. Quoting stops special search syntax from being used."""
    words = [w for w in WORD.findall(text) if len(w) > 1 or w.isdigit()]
    return (" OR " if any_word else " ").join(f'"{w}"' for w in dict.fromkeys(words))


@dataclass
class StoredMessage:
    id: int
    role: str
    content: str
    engine: str
    privacy: Privacy
    created: float
    meta: dict[str, Any] = field(default_factory=dict)

    def as_message(self) -> Message:
        return Message(self.role, self.content, self.privacy)


class HistoryStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def start(self, title: str = "New conversation") -> int:
        now = time.time()
        return self.db.execute("INSERT INTO conversations(title, created, updated) VALUES(?,?,?)", (title[:80], now, now))

    def add(
        self,
        conversation: int,
        role: str,
        content: str,
        *,
        engine: EngineKind | str = "",
        privacy: Privacy = Privacy.GENERAL,
        meta: dict[str, Any] | None = None,
    ) -> int:
        now = time.time()
        with self.db.transaction():
            row = self.db.execute(
                "INSERT INTO messages(conversation, role, content, engine, privacy, created, meta) VALUES(?,?,?,?,?,?,?)",
                (conversation, role, content, str(engine), int(privacy), now, json.dumps(meta or {}, ensure_ascii=False)),
            )
            self.db.execute("UPDATE conversations SET updated=? WHERE id=?", (now, conversation))
        return row

    def rename(self, conversation: int, title: str) -> None:
        self.db.execute("UPDATE conversations SET title=? WHERE id=?", (title.strip()[:80] or "Conversation", conversation))

    def conversations(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT c.id, c.title, c.created, c.updated, count(m.id) AS messages FROM conversations c "
            "LEFT JOIN messages m ON m.conversation = c.id GROUP BY c.id ORDER BY c.updated DESC LIMIT ?",
            (limit,),
        )

    def messages(self, conversation: int, limit: int = 500) -> list[StoredMessage]:
        rows = self.db.query(
            "SELECT * FROM (SELECT * FROM messages WHERE conversation=? ORDER BY id DESC LIMIT ?) ORDER BY id", (conversation, limit)
        )
        return [
            StoredMessage(r["id"], r["role"], r["content"], r["engine"], Privacy(r["privacy"]), r["created"], json.loads(r["meta"]))
            for r in rows
        ]

    def edit(self, message: int, content: str) -> None:
        self.db.execute("UPDATE messages SET content=? WHERE id=?", (content, message))

    def delete_message(self, message: int) -> None:
        self.db.execute("DELETE FROM messages WHERE id=?", (message,))

    def delete_conversation(self, conversation: int) -> None:
        self.db.execute("DELETE FROM conversations WHERE id=?", (conversation,))

    def delete_all(self) -> None:
        self.db.execute("DELETE FROM conversations")

    def search(self, text: str, limit: int = 50) -> list[dict[str, Any]]:
        query = match_query(text)
        if not query:
            return []
        return self.db.query(
            "SELECT m.id, m.conversation, m.role, m.content, m.created FROM messages_fts f JOIN messages m ON m.id=f.rowid "
            "WHERE messages_fts MATCH ? ORDER BY rank LIMIT ?",
            (query, limit),
        )

    def purge(self, keep_days: int) -> int:
        if keep_days <= 0:
            return 0
        limit = time.time() - keep_days * 86400
        old = self.db.query("SELECT id FROM conversations WHERE updated < ?", (limit,))
        for row in old:
            self.delete_conversation(row["id"])
        return len(old)


class MemoryStore:
    """Only stores what the user approved. Suggestions are held elsewhere until then."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, content: str, *, shareable: bool = False) -> int:
        now = time.time()
        return self.db.execute(
            "INSERT INTO memories(content, shareable, created, updated) VALUES(?,?,?,?)", (content.strip()[:500], int(shareable), now, now)
        )

    def all(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM memories ORDER BY updated DESC")

    def edit(self, memory: int, content: str, shareable: bool | None = None) -> None:
        with self.db.transaction():
            self.db.execute("UPDATE memories SET content=?, updated=? WHERE id=?", (content.strip()[:500], time.time(), memory))
            if shareable is not None:
                self.db.execute("UPDATE memories SET shareable=? WHERE id=?", (int(shareable), memory))

    def delete(self, memory: int) -> None:
        self.db.execute("DELETE FROM memories WHERE id=?", (memory,))

    def delete_all(self) -> None:
        self.db.execute("DELETE FROM memories")


class Ledger:
    """What the cloud was used for and what it cost."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, provider: str, model: str, kind: str, usage: Usage) -> None:
        self.db.execute(
            "INSERT INTO ledger(created, provider, model, kind, input_tokens, output_tokens, cost_usd) VALUES(?,?,?,?,?,?,?)",
            (time.time(), provider, model, kind, usage.input_tokens, usage.output_tokens, usage.cost_usd),
        )

    def month(self) -> Usage:
        start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
        row = (
            self.db.one(
                "SELECT coalesce(sum(input_tokens),0) i, coalesce(sum(output_tokens),0) o, "
                "coalesce(sum(cost_usd),0) c FROM ledger WHERE created >= ?",
                (start,),
            )
            or {}
        )
        return Usage(int(row["i"]), int(row["o"]), float(row["c"]))

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM ledger ORDER BY id DESC LIMIT ?", (limit,))
