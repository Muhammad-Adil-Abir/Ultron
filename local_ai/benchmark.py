"""Measures the local AI on this PC. Only numbers measured here are ever shown as performance."""

import json
import platform
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import psutil

from ultron import __version__, build_info
from ultron.core.errors import EngineUnavailable
from ultron.core.files import human_size
from ultron.core.types import CancelToken
from ultron.local_ai.engine import LocalEngine
from ultron.local_ai.server import ServerOptions, default_threads

SHORT = "In three sentences, explain what a computer program is."
LONG = (
    "A workshop makes leather bags. Each bag needs a pattern, careful cutting, stitching, edge finishing and a final check. " * 18
    + "Summarise the steps in one sentence."
)


@dataclass
class Case:
    name: str
    threads: int
    runs: int
    first_word_s: float
    first_word_range: tuple[float, float]
    read_tokens_s: float
    write_tokens_s: float
    write_range: tuple[float, float]


@dataclass
class BenchmarkReport:
    model: str
    size: int
    load_seconds: float
    read_drive_mb_s: float
    engine_ram_mb: float
    free_ram_mb: float
    cases: list[Case] = field(default_factory=list)
    best_threads: int = 0
    facts: dict[str, Any] = field(default_factory=dict)

    def passes(self) -> list[tuple[str, bool]]:
        """The pass marks proposed in the specification for the main local model."""
        best = max((c.write_tokens_s for c in self.cases), default=0)
        first = min((c.first_word_s for c in self.cases if c.name == "short"), default=99)
        return [
            ("Writes at least 8 tokens a second", best >= 8),
            ("First word within 3 seconds", first <= 3),
            ("At least 3 GB of memory left", self.free_ram_mb >= 3000),
        ]

    def text(self) -> str:
        lines = [
            f"Model: {self.model}, {human_size(self.size)}",
            f"Loading: {self.load_seconds:.1f} s",
            f"Reading the drive: {self.read_drive_mb_s:.0f} MB/s",
            f"Engine memory: {self.engine_ram_mb:.0f} MB, left free: {self.free_ram_mb:.0f} MB",
            "",
        ]
        for c in self.cases:
            lines.append(
                f"{c.name}, {c.threads} threads: first word {c.first_word_s:.2f} s, reads {c.read_tokens_s:.0f} and writes {c.write_tokens_s:.1f} tokens a second "
                f"({c.write_range[0]:.1f} to {c.write_range[1]:.1f}, {c.runs} runs)"
            )
        lines += ["", f"Best thread setting here: {self.best_threads}"] + [
            f"{'PASS' if ok else 'BELOW TARGET'}: {name}" for name, ok in self.passes()
        ]
        return "\n".join(lines)


def drive_speed(path: Path, cancel: CancelToken, limit: int = 256 * 1024 * 1024) -> float:
    """Read speed in MB/s. Windows may answer partly from memory, so a second run can look faster than the drive."""
    done, started = 0, time.perf_counter()
    with path.open("rb", buffering=0) as handle:
        while done < limit and (chunk := handle.read(4 * 1024 * 1024)):
            cancel.check()
            done += len(chunk)
    return done / 1e6 / max(time.perf_counter() - started, 1e-6)


def _once(engine: LocalEngine, prompt: str, tokens: int, cancel: CancelToken) -> tuple[float, float, float]:
    body = {"prompt": prompt, "n_predict": tokens, "temperature": 0.0, "stream": True, "cache_prompt": False, "ignore_eos": True}
    started, first = time.perf_counter(), 0.0
    timings: dict[str, Any] = {}
    with engine.server.client.stream("POST", "/completion", json=body) as response:
        for line in response.iter_lines():
            cancel.check()
            if line.startswith("data: "):
                event = json.loads(line[6:])
                first = first or time.perf_counter() - started
                timings = event.get("timings") or timings
    return first, float(timings.get("prompt_per_second", 0)), float(timings.get("predicted_per_second", 0))


def run_benchmark(
    engine: LocalEngine, cancel: CancelToken, progress: Callable[[str], None], *, runs: int = 5, tokens: int = 64
) -> BenchmarkReport:
    model = engine.library.chat_model()
    if model is None:
        raise EngineUnavailable("No local model is approved yet, Sir.")
    progress("Measuring the drive")
    speed = drive_speed(model.path, cancel)
    cores = psutil.cpu_count(logical=False) or psutil.cpu_count() or 2
    choices = sorted({max(1, cores // 2), default_threads()[0], cores})
    context = engine.settings.current.local.context_tokens
    report = BenchmarkReport(model.name, model.size, 0.0, speed, 0.0, 0.0)
    with engine._busy:
        for threads in choices:
            progress(f"Loading with {threads} threads")
            engine.server.stop()
            engine.server.start(
                model, None, ServerOptions(context, threads, cores, min_free_mb=engine.settings.current.local.min_free_ram_mb), cancel
            )
            report.load_seconds = report.load_seconds or engine.server.load_seconds
            for name, prompt in (("short", SHORT), ("long", LONG)):
                results = []
                for number in range(runs):
                    progress(f"{name} text, {threads} threads, run {number + 1} of {runs}")
                    results.append(_once(engine, prompt, tokens, cancel))
                firsts, reads, writes = zip(*results, strict=True)
                report.cases.append(
                    Case(
                        name,
                        threads,
                        runs,
                        statistics.median(firsts),
                        (min(firsts), max(firsts)),
                        statistics.median(reads),
                        statistics.median(writes),
                        (min(writes), max(writes)),
                    )
                )
            if engine.server.pid:
                report.engine_ram_mb = psutil.Process(engine.server.pid).memory_info().rss / 1e6
            report.free_ram_mb = psutil.virtual_memory().available / 1e6
        engine.server.stop()
    report.best_threads = max(report.cases, key=lambda c: c.write_tokens_s).threads
    report.facts = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "ultron": __version__,
        "engine": build_info.ENGINE_BUILD,
        "system": platform.platform(),
        "processor": platform.processor(),
        "real_cores": cores,
        "ram_gb": round(psutil.virtual_memory().total / 1024**3, 1),
        "model_sha256": model.sha256,
    }
    return report
