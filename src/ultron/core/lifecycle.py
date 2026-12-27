"""One running copy, ordered start and stop, and detection of an unclean shutdown."""

import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

from ultron.core.errors import AlreadyRunning

log = logging.getLogger(__name__)


class SingleInstance:
    """Holds an operating-system lock, so a crash releases it automatically."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._handle: IO[bytes] | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise AlreadyRunning() from exc
        self._handle = handle

    def release(self) -> None:
        if self._handle is None:
            return
        if sys.platform == "win32":
            import msvcrt

            self._handle.seek(0)
            try:
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        self._handle.close()
        self._handle = None


class RunMarker:
    """A file that exists only while ULTRON runs. Finding it at start means the last run was cut off."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def begin(self) -> bool:
        unclean = self.path.exists()
        self.path.write_text(json.dumps({"pid": os.getpid(), "started": time.time()}), encoding="utf-8")
        return unclean

    def end(self) -> None:
        self.path.unlink(missing_ok=True)


class Shutdown:
    """Runs stop steps in reverse order. One failing step never prevents the others."""

    def __init__(self) -> None:
        self._steps: list[tuple[str, Callable[[], Any]]] = []
        self.done = False

    def add(self, name: str, step: Callable[[], Any]) -> None:
        self._steps.append((name, step))

    def run(self) -> list[str]:
        if self.done:
            return []
        self.done = True
        failed = []
        for name, step in reversed(self._steps):
            try:
                step()
            except Exception:
                log.exception("stop step failed: %s", name)
                failed.append(name)
        return failed
