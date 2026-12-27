"""The contract between the action pipeline and the operating system, plus a recording version for tests."""

import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import psutil


@dataclass(frozen=True)
class AppEntry:
    name: str
    path: str  # the real program, after following any shortcut
    source: str


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    pid: int


class DesktopSystem(Protocol):
    """Reads and actions ULTRON may use. There is no method for running a command line."""

    def apps(self) -> list[AppEntry]: ...

    def launch_app(self, app: AppEntry) -> int | None:
        """Start a program with no arguments. Returns its process id when known."""
        ...

    def open_path(self, path: str) -> None: ...

    def open_url(self, url: str) -> bool: ...

    def windows(self) -> list[Window]: ...

    def close_window(self, window: Window) -> None:
        """Ask the window to close, as clicking X does, so unsaved work is still protected."""
        ...

    def resolve_link(self, path: Path) -> Path | None: ...

    def signature(self, path: Path) -> str: ...

    def program_of(self, pid: int) -> str: ...


def program_of(pid: int) -> str:
    try:
        return psutil.Process(pid).exe()
    except psutil.Error, OSError:
        return ""


class UnsupportedSystem:
    """Used on systems other than Windows, so ULTRON can be developed and tested without pretending."""

    def apps(self) -> list[AppEntry]:
        return []

    def launch_app(self, app: AppEntry) -> int | None:
        raise OSError("desktop control needs Windows")

    def open_path(self, path: str) -> None:
        raise OSError("desktop control needs Windows")

    def open_url(self, url: str) -> bool:
        raise OSError("desktop control needs Windows")

    def windows(self) -> list[Window]:
        return []

    def close_window(self, window: Window) -> None:
        raise OSError("desktop control needs Windows")

    def resolve_link(self, path: Path) -> Path | None:
        return path

    def signature(self, path: Path) -> str:
        return "Signature could not be checked"

    def program_of(self, pid: int) -> str:
        return program_of(pid)


@dataclass
class RecordingSystem:
    """A pretend desktop that records calls. It can be told to fail, to prove failures are reported honestly."""

    installed: list[AppEntry] = field(default_factory=list)
    open_windows: list[Window] = field(default_factory=list)
    calls: list[tuple[str, str]] = field(default_factory=list)
    fail: bool = False
    show_window: bool = True
    links: dict[str, str] = field(default_factory=dict)
    refuses_to_close: bool = False
    on_call: Callable[[str, str], None] | None = None
    programs: dict[int, str] = field(default_factory=dict)

    def _call(self, name: str, value: str) -> None:
        self.calls.append((name, value))
        if self.on_call:
            self.on_call(name, value)
        if self.fail:
            raise OSError("simulated failure")

    def apps(self) -> list[AppEntry]:
        return self.installed

    def launch_app(self, app: AppEntry) -> int | None:
        self._call("launch", app.path)
        pid = 40_000 + len(self.calls)
        self.programs[pid] = app.path
        if self.show_window:
            self.open_windows.append(Window(pid, app.name, pid))
        return pid

    def open_path(self, path: str) -> None:
        self._call("open_path", path)
        if self.show_window:
            self.open_windows.append(Window(len(self.calls), Path(path).name, 1))

    def open_url(self, url: str) -> bool:
        self._call("open_url", url)
        return True

    def windows(self) -> list[Window]:
        return list(self.open_windows)

    def close_window(self, window: Window) -> None:
        self._call("close", window.title)
        if not self.refuses_to_close:
            self.open_windows = [w for w in self.open_windows if w.handle != window.handle]

    def resolve_link(self, path: Path) -> Path | None:
        target = self.links.get(str(path))
        return Path(target) if target else path

    def signature(self, path: Path) -> str:
        return "Not signed by any publisher"

    def program_of(self, pid: int) -> str:
        return self.programs.get(pid, "")


def wait_until(check: Callable[[], bool], seconds: float, step: float = 0.1) -> bool:
    end = time.monotonic() + seconds
    while True:
        if check():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(step)


def current_system() -> DesktopSystem:
    if sys.platform == "win32":
        from ultron.desktop_control.windows import WindowsSystem

        return WindowsSystem()
    return UnsupportedSystem()


__all__ = ["AppEntry", "DesktopSystem", "RecordingSystem", "UnsupportedSystem", "Window", "current_system", "subprocess", "wait_until"]
