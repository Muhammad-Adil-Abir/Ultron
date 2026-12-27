"""Small file helpers that survive a sudden power cut or drive removal."""

import hashlib
import os
from collections.abc import Callable
from pathlib import Path


def write_atomic(path: Path, data: bytes) -> None:
    """Write to a neighbour file, flush it to the drive, then swap it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".new")
    with temp.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)


def sha256_file(path: Path, progress: Callable[[int], None] | None = None, stop: Callable[[], bool] | None = None) -> str:
    digest = hashlib.sha256()
    done = 0
    with path.open("rb") as handle:
        while chunk := handle.read(4 * 1024 * 1024):
            if stop and stop():
                raise InterruptedError
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(done)
    return digest.hexdigest()


def human_size(count: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if count < 1000 or unit == "GB":
            return f"{count:.0f} {unit}" if unit == "bytes" else f"{count:.1f} {unit}"
        count /= 1000
    return ""


def copy_file(source: Path, target: Path) -> None:
    """Copies a file and waits until it is really on the drive, which matters for a USB drive that may be pulled out."""
    with source.open("rb") as src, target.open("wb") as dst:
        while chunk := src.read(4 * 1024 * 1024):
            dst.write(chunk)
        dst.flush()
        os.fsync(dst.fileno())
