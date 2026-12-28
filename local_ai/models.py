"""Model library: discovery, fingerprints and approval. Only approved, unchanged files are ever loaded."""

import hashlib
import json
import logging
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from importlib import resources
from pathlib import Path
from typing import Any

from ultron.core.config import SettingsStore
from ultron.core.errors import UltronError
from ultron.core.files import sha256_file, write_atomic
from ultron.core.paths import AppPaths
from ultron.local_ai.gguf import ModelFileError, read_gguf

log = logging.getLogger(__name__)
EDGE = 1024 * 1024


@dataclass(frozen=True)
class CatalogItem:
    id: str
    name: str
    file: str
    kind: str
    size: int
    sha256: str
    licence: str
    licence_url: str
    maker: str
    source: str
    url: str
    note: str


def load_catalog() -> list[CatalogItem]:
    raw = json.loads(resources.files("ultron.local_ai").joinpath("catalog.json").read_text(encoding="utf-8"))
    return [CatalogItem(**item) for item in raw["models"]]


@dataclass(frozen=True)
class ModelRecord:
    path: Path
    name: str
    kind: str
    architecture: str
    quantization: str
    context: int
    layers: int
    size: int
    approved: bool = False
    sha256: str = ""
    licence: str = "unknown"
    problem: str = ""


def quick_mark(path: Path) -> str:
    """Fast fingerprint of size, start and end. A changed file is caught without reading gigabytes at every start."""
    size = path.stat().st_size
    digest = hashlib.sha256(str(size).encode())
    with path.open("rb") as handle:
        digest.update(handle.read(EDGE))
        if size > EDGE:
            handle.seek(max(EDGE, size - EDGE))
            digest.update(handle.read(EDGE))
    return digest.hexdigest()


class ModelLibrary:
    def __init__(self, paths: AppPaths, settings: SettingsStore) -> None:
        self.paths = paths
        self.settings = settings
        self.file = paths.settings_file.with_name("approved-models.json")
        self._lock = threading.RLock()
        self._approved: dict[str, dict[str, Any]] = self._load()
        self._seen: dict[Path, tuple[tuple[int, int], ModelRecord]] = {}
        self.catalog = load_catalog()

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
            return {str(k): dict(v) for k, v in raw.items()}
        except FileNotFoundError:
            return {}
        except OSError, ValueError, TypeError, AttributeError:
            log.warning("approved model list unreadable; every model must be approved again")
            return {}

    def _save(self) -> None:
        write_atomic(self.file, json.dumps(self._approved, indent=1).encode("utf-8"))

    def folders(self) -> list[Path]:
        return [self.paths.models, *(Path(f) for f in self.settings.current.local.extra_folders)]

    def scan(self, *, fresh: bool = True) -> list[ModelRecord]:
        found: dict[Path, ModelRecord] = {}
        for folder in self.folders():
            if not folder.is_dir():
                continue
            for path in sorted(folder.rglob("*.gguf")):
                if path.resolve() not in found:
                    found[path.resolve()] = self.inspect(path.resolve(), fresh=fresh)
        return sorted(found.values(), key=lambda r: (not r.approved, r.kind != "chat", -r.size))

    def inspect(self, path: Path, *, fresh: bool = True) -> ModelRecord:
        """`fresh=False` may answer from memory while size and time are unchanged. Loading always reads the file again."""
        info = path.stat()
        stamp = (info.st_size, info.st_mtime_ns)
        with self._lock:
            known = self._seen.get(path)
            if not fresh and known is not None and known[0] == stamp:
                return known[1]
        record = self._inspect(path)
        with self._lock:
            self._seen[path] = (stamp, record)
        return record

    def _inspect(self, path: Path) -> ModelRecord:
        size = path.stat().st_size
        try:
            info = read_gguf(path)
        except ModelFileError as exc:
            return ModelRecord(path, path.name, "chat", "", "", 0, 0, size, problem=exc.user_message)
        record = ModelRecord(path, info.name or path.stem, info.kind, info.architecture, info.quantization, info.context, info.layers, size)
        entry = self._approved.get(self.paths.store(path))
        if entry is None:
            return record
        if entry.get("size") != size or entry.get("mark") != quick_mark(path):
            return replace(record, problem="This file changed after it was approved, Sir. Please check it again.")
        return replace(
            record,
            approved=True,
            sha256=entry.get("sha256", ""),
            licence=entry.get("licence", "unknown"),
            name=entry.get("name") or record.name,
        )

    def approve(self, path: Path, progress: Callable[[int], None] | None = None, stop: Callable[[], bool] | None = None) -> ModelRecord:
        """Read the whole file once, compare it with the catalogue when it is listed there, and remember it."""
        path = path.resolve()
        info = read_gguf(path)
        digest = sha256_file(path, progress, stop)
        known = next((c for c in self.catalog if c.sha256 == digest), None)
        same_name = next((c for c in self.catalog if c.file.lower() == path.name.lower() and c.size == path.stat().st_size), None)
        if known is None and same_name is not None:
            raise ModelFileError("This file has a known name but the wrong contents, Sir, so I refused it.")
        with self._lock:
            self._approved[self.paths.store(path)] = {
                "sha256": digest,
                "size": path.stat().st_size,
                "mark": quick_mark(path),
                "added": time.time(),
                "licence": known.licence if known else "unknown",
                "name": known.name if known else (info.name or path.stem),
                "source": known.source if known else "added by the user",
            }
            self._save()
        return self.inspect(path)

    def forget(self, path: Path) -> None:
        with self._lock:
            self._seen.pop(path.resolve(), None)
            if self._approved.pop(self.paths.store(path.resolve()), None) is not None:
                self._save()

    def add_file(self, source: Path, progress: Callable[[int], None] | None = None, stop: Callable[[], bool] | None = None) -> ModelRecord:
        """Copy a model chosen by the user into the models folder, then approve it."""
        read_gguf(source)
        size, free = source.stat().st_size, shutil.disk_usage(self.paths.models).free
        if size > free * 0.95:
            raise UltronError("There is not enough free space for that model, Sir.")
        target = self.paths.models / source.name
        if target.exists():
            raise UltronError("A model with that file name is already in my models folder, Sir.")
        partial = target.with_suffix(".partial")
        try:
            with source.open("rb") as src, partial.open("wb") as dst:
                done = 0
                while chunk := src.read(4 * EDGE):
                    if stop and stop():
                        raise InterruptedError
                    dst.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        return self.approve(target, stop=stop)

    def _pick(self, stored: str, kind: str, fresh: bool) -> ModelRecord | None:
        if stored:
            path = self.paths.load(stored)
            if path.is_file():
                record = self.inspect(path.resolve(), fresh=fresh)
                return record if record.approved and not record.problem else None
            return None
        usable = [r for r in self.scan(fresh=fresh) if r.approved and not r.problem and r.kind == kind]
        return usable[0] if usable else None

    def chat_model(self, *, fresh: bool = False) -> ModelRecord | None:
        return self._pick(self.settings.current.local.model, "chat", fresh)

    def vision_addon(self, *, fresh: bool = False) -> ModelRecord | None:
        """Only used when chosen, because an add-on must match its own model."""
        stored = self.settings.current.local.vision_addon
        return self._pick(stored, "vision", fresh) if stored else None

    def embedding_model(self, *, fresh: bool = False) -> ModelRecord | None:
        stored = self.settings.current.local.embedding_model
        return self._pick(stored, "embedding", fresh) if stored else None

    def register(self) -> list[dict[str, Any]]:
        """Licence register entries for the diagnostics report."""
        return [{"file": k, **v} for k, v in self._approved.items()] + [asdict(c) for c in self.catalog]
