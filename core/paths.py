"""Finds ULTRON's own folder whatever the drive letter, and keeps every write inside it."""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from ultron.core.errors import PathError

MARKER = "ultron.portable"


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def logs(self) -> Path:
        return self.data / "logs"

    @property
    def temp(self) -> Path:
        return self.data / "temp"

    @property
    def settings_file(self) -> Path:
        return self.data / "settings" / "settings.json"

    @property
    def themes(self) -> Path:
        return self.data / "themes"

    @property
    def database(self) -> Path:
        return self.data / "ultron.db"

    @property
    def vault(self) -> Path:
        return self.root / "vault"

    @property
    def models(self) -> Path:
        return self.root / "models"

    @property
    def engine(self) -> Path:
        return self.root / "engine"

    @property
    def backups(self) -> Path:
        return self.root / "recovery" / "backups"

    @property
    def reports(self) -> Path:
        return self.root / "docs" / "test-reports"

    @classmethod
    def discover(cls, start: Path | None = None) -> AppPaths:
        """ULTRON_HOME wins (development and tests); otherwise walk up to the portable marker file."""
        override = os.environ.get("ULTRON_HOME")
        if override:
            return cls(Path(override).resolve())
        here = (start or Path(__file__)).resolve()
        for folder in [here, *here.parents]:
            if (folder / MARKER).is_file():
                return cls(folder)
        raise PathError(detail=f"no {MARKER} above {here}")

    def prepare(self) -> AppPaths:
        """Create the runtime folders and prove the location is writable."""
        try:
            for folder in (self.logs, self.temp, self.settings_file.parent, self.vault, self.models, self.backups):
                folder.mkdir(parents=True, exist_ok=True)
            probe = self.temp / ".write-test"
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError as exc:
            raise PathError(detail=str(exc)) from exc
        return self

    def inside(self, path: Path) -> Path:
        """Return the resolved path, refusing anything outside the ULTRON folder."""
        full = (path if path.is_absolute() else self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise PathError("I refused to write outside my own folder, Sir.", detail=str(full))
        return full

    def store(self, path: Path) -> str:
        """Paths inside the folder are saved relative, so they survive a changed drive letter."""
        full = path.resolve()
        return full.relative_to(self.root).as_posix() if full.is_relative_to(self.root) else str(full)

    def load(self, stored: str) -> Path:
        path = Path(stored)
        return path if path.is_absolute() else (self.root / path)

    def clear_temp(self) -> None:
        for item in self.temp.iterdir() if self.temp.is_dir() else []:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
