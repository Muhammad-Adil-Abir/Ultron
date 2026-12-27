"""Checks ULTRON's own program files against the list made when the package was built."""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ultron.core.files import sha256_file

log = logging.getLogger(__name__)
MANIFEST = "MANIFEST.json"


@dataclass
class IntegrityReport:
    available: bool = False
    checked: int = 0
    changed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    unexpected: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.available and not (self.changed or self.missing or self.unexpected)


def check_program(root: Path, *, full: bool = False, progress: Callable[[int, int], None] | None = None) -> IntegrityReport:
    """The quick check covers ULTRON's own code and the AI engine; the full check covers every packaged file."""
    report = IntegrityReport()
    manifest = root / MANIFEST
    if not manifest.is_file():
        return report
    try:
        files: dict[str, str] = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    except (ValueError, KeyError, OSError) as exc:
        log.warning("manifest unreadable: %s", type(exc).__name__)
        report.available, report.changed = True, [MANIFEST]
        return report
    report.available = True
    own = "app/lib/ultron/"
    wanted = {n: h for n, h in files.items() if full or n.startswith((own, "engine/")) or "/" not in n}
    for index, (name, digest) in enumerate(wanted.items()):
        path = root / name
        if not path.is_file():
            report.missing.append(name)
        elif sha256_file(path) != digest:
            report.changed.append(name)
        report.checked += 1
        if progress:
            progress(index + 1, len(wanted))
    # A planted library next to the programs would be loaded by Windows, so extra program files matter.
    for folder in (root, root / "engine", root / own):
        for item in folder.iterdir() if folder.is_dir() else []:
            name = item.relative_to(root).as_posix()
            if item.is_file() and item.suffix.lower() in (".dll", ".exe", ".pyd", ".py") and name not in files:
                report.unexpected.append(name)
    return report
