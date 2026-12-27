"""Encrypted backup and restore.

A backup holds the database, vault, cloud keys and settings. It opens with the vault password or the
recovery key alone, so it works even when the original drive is lost. Restore always writes to a new
folder and checks everything before the live files are replaced.
"""

import hashlib
import io
import json
import logging
import os
import shutil
import tarfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ultron import __version__
from ultron.core.errors import BackupError, DatabaseError
from ultron.core.files import copy_file, sha256_file
from ultron.core.paths import AppPaths
from ultron.data.database import Database
from ultron.security.vault import Vault, check_header, derive, unwrap_master

log = logging.getLogger(__name__)
MAGIC = b"ULTRONBK1\n"
CHUNK = 1024 * 1024
SUFFIX = ".ubk"
KEEP = 7
ITEMS = ("vault/vault.json", "vault/encrypted/secrets.bin", "data/ultron.db", "data/settings/settings.json")


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    created: float
    version: str
    size: int


def _bound(header: bytes, index: int, last: bool) -> bytes:
    return hashlib.sha256(header).digest() + index.to_bytes(8, "big") + (b"L" if last else b"M")


def _nonce(index: int) -> bytes:
    """A counter is safe here because every backup has its own key."""
    return index.to_bytes(12, "big")


def _purpose(salt: str) -> str:
    return f"backup:{salt}"


def create_backup(paths: AppPaths, vault: Vault, db: Database, folder: Path | None = None) -> BackupInfo:
    """Write one encrypted backup file, then read it back completely to prove it can be restored."""
    target_folder = folder or paths.backups
    created = time.time()
    name = time.strftime("ultron-%Y%m%d-%H%M%S", time.localtime(created))
    target = target_folder / (name + SUFFIX)
    partial = target.with_suffix(".partial")
    work = paths.temp / f"backup-{os.getpid()}-{int(created * 1000)}"
    try:
        target_folder.mkdir(parents=True, exist_ok=True)
        (work / "data" / "settings").mkdir(parents=True)
        (work / "vault" / "encrypted").mkdir(parents=True)
        db.copy_to(work / "data" / "ultron.db")
        copy_file(vault.header_file, work / "vault" / "vault.json")
        copy_file(vault.secrets_file, work / "vault" / "encrypted" / "secrets.bin")
        if paths.settings_file.is_file():
            copy_file(paths.settings_file, work / "data" / "settings" / "settings.json")
        manifest = {item: sha256_file(work / item) for item in ITEMS if (work / item).is_file()}
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w:gz") as tar:
            blob = json.dumps(manifest).encode()
            entry = tarfile.TarInfo("manifest.json")
            entry.size = len(blob)
            tar.addfile(entry, io.BytesIO(blob))
            for item in manifest:
                tar.add(work / item, arcname=item)
        _write_encrypted(partial, packed.getvalue(), vault, created)
        _read_encrypted(partial, vault.key)
        partial.replace(target)
    except OSError as exc:
        raise BackupError(detail=str(exc)) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)
        partial.unlink(missing_ok=True)
    if folder is None:
        for old in list_backups(target_folder)[KEEP:]:
            old.path.unlink(missing_ok=True)
    return BackupInfo(target, created, __version__, target.stat().st_size)


def _write_encrypted(target: Path, data: bytes, vault: Vault, created: float) -> None:
    salt = os.urandom(16).hex()
    header = json.dumps({"version": __version__, "created": created, "salt": salt, "vault": vault.header()}).encode()
    cipher = AESGCM(vault.key(_purpose(salt)))
    with target.open("wb") as out:
        out.write(MAGIC + len(header).to_bytes(4, "big") + header)
        pieces = [data[i : i + CHUNK] for i in range(0, len(data), CHUNK)] or [b""]
        for index, piece in enumerate(pieces):
            sealed = cipher.encrypt(_nonce(index), piece, _bound(header, index, index == len(pieces) - 1))
            out.write(len(sealed).to_bytes(4, "big") + sealed)
        out.flush()
        os.fsync(out.fileno())


def _read_header(handle: Any) -> tuple[dict[str, Any], bytes]:
    if handle.read(len(MAGIC)) != MAGIC:
        raise BackupError("That file is not one of my backups, Sir.")
    size = int.from_bytes(handle.read(4), "big")
    if not 0 < size < 100_000:
        raise BackupError("That backup is damaged, Sir.")
    raw = handle.read(size)
    try:
        header = json.loads(raw)
        check_header(header["vault"])
        if len(bytes.fromhex(header["salt"])) != 16:
            raise ValueError("salt")
    except (ValueError, KeyError, TypeError) as exc:
        raise BackupError("That backup is damaged, Sir.", detail=type(exc).__name__) from exc
    return header, raw


def _read_encrypted(path: Path, key_for: Callable[[str], bytes]) -> bytes:
    out = bytearray()
    with path.open("rb") as handle:
        header, raw = _read_header(handle)
        cipher, index = AESGCM(key_for(_purpose(header["salt"]))), 0
        size = handle.read(4)
        while size:
            length = int.from_bytes(size, "big")
            sealed = handle.read(length) if 16 <= length <= CHUNK + 16 else b""
            size = handle.read(4)
            try:
                out += cipher.decrypt(_nonce(index), sealed, _bound(raw, index, not size))
            except (InvalidTag, ValueError) as exc:
                raise BackupError("That backup was changed or cut short, Sir, so I refused it.") from exc
            index += 1
        if index == 0:
            raise BackupError("That backup was changed or cut short, Sir, so I refused it.")
    return bytes(out)


def list_backups(folder: Path) -> list[BackupInfo]:
    found = []
    for path in folder.glob("*" + SUFFIX):
        try:
            with path.open("rb") as handle:
                header, _ = _read_header(handle)
            found.append(BackupInfo(path, float(header["created"]), str(header["version"]), path.stat().st_size))
        except BackupError, OSError:
            continue
    return sorted(found, key=lambda b: b.created, reverse=True)


def restore_to_folder(backup: Path, target: Path, *, password: str | None = None, recovery: str | None = None) -> list[str]:
    """Unpack into a new empty folder and verify every file, including the database itself."""
    try:
        with backup.open("rb") as handle:
            header, _ = _read_header(handle)
    except OSError as exc:
        raise BackupError("I could not read that backup file, Sir.", detail=str(exc)) from exc
    master = unwrap_master(header["vault"], password=password, recovery=recovery)
    data = _read_encrypted(backup, lambda purpose: derive(master, purpose))
    if target.exists() and any(target.iterdir()):
        raise BackupError("The restore folder must be empty, Sir.")
    target.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            tar.extractall(target, filter="data")
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        for name, digest in manifest.items():
            if name not in ITEMS or sha256_file(target / name) != digest:
                raise BackupError("A file inside that backup does not match its record, Sir.", detail=name)
        check = Database(target / "data" / "ultron.db", derive(master, "database"))
        healthy = check.healthy()
        check.close()
        if not healthy:
            raise BackupError("The database inside that backup is damaged, Sir.")
    except (tarfile.TarError, OSError, ValueError, DatabaseError) as exc:
        shutil.rmtree(target, ignore_errors=True)
        raise BackupError("That backup could not be restored, Sir. Your current data was not touched.", detail=str(exc)) from exc
    except BackupError:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return sorted(manifest)


def switch_to_restored(paths: AppPaths, restored: Path) -> Path:
    """Move the live files aside, then move the verified restored files in. The old files are kept."""
    aside = paths.root / "recovery" / time.strftime("replaced-%Y%m%d-%H%M%S")
    moved: list[tuple[Path, Path]] = []
    try:
        for item in ITEMS:
            new = restored / item
            if not new.is_file():
                continue
            live, kept = paths.root / item, aside / item
            if live.exists():
                kept.parent.mkdir(parents=True, exist_ok=True)
                live.replace(kept)
                moved.append((live, kept))
            live.parent.mkdir(parents=True, exist_ok=True)
            copy_file(new, live)
    except OSError as exc:
        for live, kept in moved:
            copy_file(kept, live)
        raise BackupError("I could not switch to the restored data, Sir, so I put everything back.", detail=str(exc)) from exc
    shutil.rmtree(restored, ignore_errors=True)
    return aside
