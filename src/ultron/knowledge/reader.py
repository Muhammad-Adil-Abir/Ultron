"""Runs the document reader process with a time limit, and stops it when the user presses Stop."""

import base64
import json
import logging
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ultron.core.child import python_role, spawn, stop
from ultron.core.errors import DocumentError, VisionUnavailable
from ultron.core.types import CancelToken, ImagePart

log = logging.getLogger(__name__)
MEMORY_MB = 1500


@dataclass(frozen=True)
class DocumentText:
    pages: list[str]
    kind: str

    @property
    def text(self) -> str:
        return "\n\n".join(self.pages)


def _ask(request: dict[str, Any], cancel: CancelToken, seconds: float) -> dict[str, Any]:
    process = spawn(
        python_role("ultron.knowledge.worker"),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        memory_mb=MEMORY_MB,
    )
    result: dict[str, bytes] = {}

    def talk() -> None:
        try:
            result["out"] = process.communicate(json.dumps({**request, "memory_mb": MEMORY_MB}).encode() + b"\n")[0]
        except OSError, ValueError:
            result["out"] = b""

    thread = threading.Thread(target=talk, daemon=True)
    thread.start()
    end = time.monotonic() + seconds
    try:
        while thread.is_alive():
            thread.join(0.05)
            cancel.check()
            if time.monotonic() > end:
                raise DocumentError("That file took too long to read, Sir, so I stopped.")
    finally:
        stop(process, grace=0.5)
    try:
        reply = json.loads(result.get("out") or b"")
    except ValueError as exc:
        raise DocumentError("That file made the document reader stop, Sir. I closed it safely.") from exc
    return dict(reply)


def read_document(path: Path, cancel: CancelToken | None = None, *, seconds: float = 120) -> DocumentText:
    if not path.is_file():
        raise DocumentError("I could not find that file, Sir.")
    reply = _ask({"op": "text", "path": str(path)}, cancel or CancelToken(), seconds)
    if not reply.get("ok"):
        log.info("document refused: %s", reply.get("detail", ""))
        raise DocumentError(f"I could not read {path.name}, Sir. {reply.get('error', '')}")
    if not any(p.strip() for p in reply["pages"]):
        raise DocumentError(f"I found no text in {path.name}, Sir. It may be a scan. You can share its pages with me as pictures instead.")
    return DocumentText(reply["pages"], reply["kind"])


def read_image(source: Path | bytes, name: str = "", cancel: CancelToken | None = None, *, seconds: float = 45) -> ImagePart:
    if isinstance(source, Path):
        request, label = {"op": "image", "path": str(source)}, name or source.name
    else:
        request, label = {"op": "image", "data": base64.b64encode(source).decode("ascii")}, name or "picture"
    reply = _ask(request, cancel or CancelToken(), seconds)
    if not reply.get("ok"):
        raise VisionUnavailable(f"I could not open {label}, Sir. {reply.get('error', '')}")
    return ImagePart(reply["mime"], base64.b64decode(reply["data"]), label, reply["width"], reply["height"])
