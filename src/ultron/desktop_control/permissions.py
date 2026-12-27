"""Remembered permissions, linked names and the level of every request."""

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ultron.data.database import Database
from ultron.desktop_control.actions import Level
from ultron.desktop_control.targets import Target


def tidy(name: str) -> str:
    text = re.sub(r"\s+", " ", name.strip().casefold())
    text = re.sub(r"^(?:my|the|our)\s+", "", text)
    return re.sub(r"\s+(?:project|folder|app|application|program|website|site)$", "", text)


@dataclass(frozen=True)
class Grant:
    id: int
    kind: str
    target: str
    label: str
    created: float


class PermissionStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def grants(self) -> list[Grant]:
        return [
            Grant(r["id"], r["kind"], r["target"], r["label"], r["created"])
            for r in self.db.query("SELECT * FROM grants ORDER BY kind, label")
        ]

    def allow(self, target: Target) -> None:
        self.db.execute(
            "INSERT INTO grants(kind, target, label, created) VALUES(?,?,?,?) ON CONFLICT(kind, target) DO NOTHING",
            (target.kind, target.key, target.label, time.time()),
        )

    def revoke(self, grant: int) -> None:
        self.db.execute("DELETE FROM grants WHERE id=?", (grant,))

    def revoke_all(self) -> None:
        self.db.execute("DELETE FROM grants")

    def allowed(self, target: Target) -> bool:
        return self.db.one("SELECT 1 AS ok FROM grants WHERE kind=? AND target=?", (target.kind, target.key)) is not None

    def level(self, target: Target) -> Level:
        """A sensitive target asks every time, even if an older permission exists for it."""
        if target.sensitive or target.kind == "settings":
            return Level.SENSITIVE
        return Level.ALLOWED if self.allowed(target) else Level.NEW

    # Folders that file search may look in -----------------------------------------------------------
    def search_folders(self) -> list[Path]:
        return [Path(r["target"]) for r in self.db.query("SELECT target FROM grants WHERE kind='search' ORDER BY label")]

    def add_search_folder(self, folder: Path) -> None:
        path = folder.resolve()
        self.db.execute(
            "INSERT INTO grants(kind, target, label, created) VALUES('search',?,?,?) ON CONFLICT(kind, target) DO NOTHING",
            (str(path), path.name or str(path), time.time()),
        )

    # Names such as "RAWHIDE project" that the user linked to a real place ----------------------------
    def link(self, name: str, kind: str, target: str) -> None:
        self.db.execute(
            "INSERT INTO aliases(name, kind, target, created) VALUES(?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET kind=excluded.kind, target=excluded.target",
            (tidy(name), kind, target, time.time()),
        )

    def unlink(self, name: str) -> None:
        self.db.execute("DELETE FROM aliases WHERE name=?", (tidy(name),))

    def linked(self, name: str) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM aliases WHERE name=?", (tidy(name),))

    def links(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM aliases ORDER BY name")
