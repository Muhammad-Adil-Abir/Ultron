"""Technical log inside the ULTRON folder. Secrets are removed and conversation text is never logged."""

import logging
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

from ultron.core.redact import redact

FORMAT = "%(asctime)s %(levelname)-7s %(process)d %(name)s: %(message)s"


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging(folder: Path, *, name: str = "ultron", keep_days: int = 14, level: int = logging.INFO) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    purge_old_logs(folder, keep_days)
    target = folder / f"{name}.log"
    handler = RotatingFileHandler(target, maxBytes=2_000_000, backupCount=5, encoding="utf-8", delay=True)
    handler.setFormatter(RedactingFormatter(FORMAT))
    root = logging.getLogger()
    for old in list(root.handlers):
        if isinstance(old, RotatingFileHandler):
            root.removeHandler(old)
            old.close()
    root.addHandler(handler)
    root.setLevel(level)
    for noisy in ("httpx", "httpcore", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return target


def purge_old_logs(folder: Path, keep_days: int) -> int:
    limit = time.time() - keep_days * 86400
    removed = 0
    for item in folder.glob("*.log*"):
        try:
            if item.stat().st_mtime < limit:
                item.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def install_crash_logging() -> None:
    log = logging.getLogger("ultron.crash")

    def report(kind: type[BaseException], value: BaseException, trace: TracebackType | None) -> None:
        if not issubclass(kind, KeyboardInterrupt):
            log.critical("unhandled error", exc_info=(kind, value, trace))

    def thread_report(args: threading.ExceptHookArgs) -> None:
        if args.exc_value is not None:
            report(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = report
    threading.excepthook = thread_report
