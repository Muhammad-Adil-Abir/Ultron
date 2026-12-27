"""File search. It looks only inside folders the user approved and never opens what it finds."""

import os
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ultron.core.types import CancelToken

SKIP = {"node_modules", ".git", "__pycache__", "$recycle.bin", "system volume information", ".venv", "venv", "appdata"}
KINDS = {
    "database": (".sql", ".db", ".sqlite", ".sqlite3", ".bak", ".dump", ".mdb", ".accdb", ".mdf", ".dmp", ".backup"),
    "backup": (".bak", ".backup", ".sql", ".dump", ".zip", ".7z", ".rar", ".gz", ".tar", ".dmp", ".old", ".ubk"),
    "pdf": (".pdf",),
    "word": (".docx", ".doc"),
    "excel": (".xlsx", ".xls", ".csv"),
    "spreadsheet": (".xlsx", ".xls", ".csv", ".ods"),
    "photo": (".jpg", ".jpeg", ".png", ".heic", ".webp"),
    "picture": (".jpg", ".jpeg", ".png", ".gif", ".webp"),
    "image": (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"),
    "video": (".mp4", ".mkv", ".mov", ".avi", ".webm"),
    "song": (".mp3", ".flac", ".wav", ".m4a"),
    "archive": (".zip", ".7z", ".rar", ".gz", ".tar"),
    "zip": (".zip",),
    "script": (".py", ".js", ".ts", ".sh", ".ps1", ".bat"),
}


@dataclass(frozen=True)
class Found:
    path: Path
    modified: float
    size: int
    score: int


def find_files(
    query: str, folders: Iterable[Path], *, newest: bool = False, limit: int = 12, cancel: CancelToken | None = None, seconds: float = 20
) -> list[Found]:
    words = [w for w in re.findall(r"[\w\u0980-\u09FF.\-]+", query.casefold()) if w not in ("the", "my", "a", "of", "file", "files")]
    singular = {w: w.removesuffix("s") if w.removesuffix("s") in KINDS else w for w in words}
    kinds = [k for k in singular.values() if k in KINDS]
    names = [w for w, k in singular.items() if k not in KINDS]
    end = time.monotonic() + seconds
    found: dict[Path, Found] = {}
    for folder in folders:
        for root, dirs, files in os.walk(folder, followlinks=False):
            dirs[:] = [d for d in dirs if d.casefold() not in SKIP and not d.startswith(".")]
            if cancel:
                cancel.check()
            if time.monotonic() > end:
                return _rank(found.values(), newest, limit)
            place = os.path.relpath(root, folder).casefold()
            for name in files:
                low = name.casefold()
                suffix = Path(low).suffix
                score = 0
                for word in names:
                    score += 10 if word in low else 4 if word in place else -100
                for kind in kinds:
                    score += 6 if suffix in KINDS[kind] else 0
                    score += 8 if kind in low else 3 if kind in place else 0
                if score <= 0:
                    continue
                path = Path(root) / name
                try:
                    info = path.stat()
                except OSError:
                    continue
                found[path] = Found(path, info.st_mtime, info.st_size, score)
    return _rank(found.values(), newest, limit)


def _rank(items: Iterable[Found], newest: bool, limit: int) -> list[Found]:
    ranked = sorted(items, key=lambda f: (-f.score, -f.modified))
    if newest and ranked:
        good = [f for f in ranked if f.score >= ranked[0].score * 0.6]
        ranked = sorted(good, key=lambda f: -f.modified)
    return ranked[:limit]
