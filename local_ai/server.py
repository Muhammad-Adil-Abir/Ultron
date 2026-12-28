"""Runs the bundled llama.cpp program: only on this PC, with a new random key at every start."""

import logging
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import psutil

from ultron.core.child import spawn, stop
from ultron.core.errors import EngineError, EngineUnavailable
from ultron.core.files import human_size
from ultron.core.types import CancelToken
from ultron.local_ai.models import ModelRecord

log = logging.getLogger(__name__)
MB = 1024 * 1024


@dataclass(frozen=True)
class ServerOptions:
    context: int = 4096
    threads: int = 0
    batch_threads: int = 0
    embeddings: bool = False
    min_free_mb: int = 1200


def engine_file(folder: Path) -> Path:
    return folder / ("llama-server.exe" if sys.platform == "win32" else "llama-server")


def default_threads() -> tuple[int, int]:
    """Writing is limited by memory speed, so two cores are left for Windows. Reading uses every real core."""
    cores = psutil.cpu_count(logical=False) or psutil.cpu_count() or 4
    return max(1, cores - 2 if cores > 4 else cores), max(1, cores)


def memory_needed(model: ModelRecord, addon: ModelRecord | None, context: int) -> int:
    """Estimate in bytes: weights, a generous context allowance and fixed working space."""
    per_token = max(model.layers, 16) * 6 * 1024
    return int(model.size * 1.05) + (int(addon.size * 1.2) if addon else 0) + context * per_token + 250 * MB


class LlamaServer:
    def __init__(self, folder: Path) -> None:
        self.program = engine_file(folder)
        self.model: ModelRecord | None = None
        self.addon: ModelRecord | None = None
        self.options = ServerOptions()
        self.load_seconds = 0.0
        self._process: Any = None
        self._client: httpx.Client | None = None
        self._lock = threading.RLock()
        self._tail: deque[str] = deque(maxlen=60)

    @property
    def available(self) -> bool:
        return self.program.is_file()

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None and self._client is not None

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None and self._process.poll() is None else None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            raise EngineUnavailable()
        return self._client

    def matches(self, model: ModelRecord, addon: ModelRecord | None, options: ServerOptions) -> bool:
        same_addon = (addon.path if addon else None) == (self.addon.path if self.addon else None)
        return self.running and self.model is not None and self.model.path == model.path and same_addon and self.options == options

    def start(self, model: ModelRecord, addon: ModelRecord | None, options: ServerOptions, cancel: CancelToken) -> None:
        with self._lock:
            if self.matches(model, addon, options):
                return
            self.stop()
            if not self.available:
                raise EngineUnavailable("My local AI engine file is missing, Sir. Please run the program check in Settings.")
            if not model.approved or model.problem or (addon is not None and (not addon.approved or addon.problem)):
                raise EngineUnavailable("That model is not approved, Sir, so I did not load it.")
            context = min(options.context, model.context) if model.context else options.context
            needed = memory_needed(model, addon, context)
            free = psutil.virtual_memory().available
            if free - needed < options.min_free_mb * MB:
                raise EngineUnavailable(
                    f"There is not enough free memory for this model, Sir. It needs about {human_size(needed)} and "
                    f"{human_size(free)} is free. Please close some programs or choose a smaller model."
                )
            self._launch(model, addon, options, context, cancel)

    def _launch(self, model: ModelRecord, addon: ModelRecord | None, options: ServerOptions, context: int, cancel: CancelToken) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        key = secrets.token_urlsafe(32)
        write, read = default_threads()
        command = [
            str(self.program),
            "--model",
            str(model.path),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--offline",
            "--no-ui",
            "--no-agent",
            "--no-slots",
            "--parallel",
            "1",
            "--ctx-size",
            str(context),
            "--threads",
            str(options.threads or write),
            "--threads-batch",
            str(options.batch_threads or options.threads or read),
            "--threads-http",
            "2",
            "--cache-ram",
            "0",
            "--reasoning",
            "off",
            "--log-verbosity",
            "1",
            "--log-colors",
            "off",
        ]
        if addon is not None:
            command += ["--mmproj", str(addon.path), "--image-max-tokens", "1024"]
        if options.embeddings:
            command += ["--embeddings", "--ubatch-size", str(min(context, 2048))]
            if model.kind != "embedding":
                command += ["--pooling", "mean"]
        started = time.perf_counter()
        self._tail.clear()
        # The key goes through the environment, because command lines are visible to other programs.
        self._process = spawn(
            command,
            env={"LLAMA_API_KEY": key},
            cwd=self.program.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        threading.Thread(target=self._drain, args=(self._process,), daemon=True, name="engine-log").start()
        client = httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Authorization": f"Bearer {key}"},
            trust_env=False,
            timeout=httpx.Timeout(600, connect=5),
        )
        try:
            self._wait_ready(client, cancel)
        except BaseException:
            client.close()
            self.stop()
            raise
        self._client, self.model, self.addon, self.options = client, model, addon, options
        self.load_seconds = time.perf_counter() - started
        log.info("engine ready: %s in %.1f s", model.path.name, self.load_seconds)

    def _wait_ready(self, client: httpx.Client, cancel: CancelToken, limit: float = 300) -> None:
        end = time.monotonic() + limit
        while time.monotonic() < end:
            cancel.check()
            if self._process.poll() is not None:
                log.error("engine stopped while loading: %s", " | ".join(list(self._tail)[-6:]))
                raise EngineError("The local model could not be loaded, Sir. The file may not suit this engine.")
            try:
                if client.get("/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            cancel.wait(0.1)
        raise EngineError("The local model took too long to load, Sir. The drive may be slow.")

    def _drain(self, process: Any) -> None:
        for raw in process.stderr:
            self._tail.append(raw.decode("utf-8", "replace").strip()[:300])

    def stop(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()
            self._client = None
            stop(self._process)
            self._process = None
            self.model = self.addon = None
