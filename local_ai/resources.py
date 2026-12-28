"""Real CPU and memory readings for the status panel, for this PC and for ULTRON itself."""

import os
import threading
import time
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class Reading:
    cpu_percent: float
    ram_percent: float
    ram_used_gb: float
    ram_total_gb: float
    own_ram_mb: float
    own_cpu_percent: float


class ResourceMonitor:
    def __init__(self) -> None:
        self._processes: dict[int, psutil.Process] = {}
        self._lock = threading.Lock()
        self._times = self._cpu_times()
        self._measured = time.monotonic()
        self._cpu = 0.0

    @staticmethod
    def _cpu_times() -> tuple[float, float]:
        """(busy, all) processor seconds since Windows started."""
        t = psutil.cpu_times()
        whole = t.user + t.system + t.idle + getattr(t, "nice", 0.0) + getattr(t, "iowait", 0.0)
        return whole - t.idle - getattr(t, "iowait", 0.0), whole

    def cpu_percent(self) -> float:
        """Use since the last reading. Readings less than half a second apart would be chance, so the last one is kept."""
        with self._lock:
            if time.monotonic() - self._measured >= 0.5:
                busy, whole = self._cpu_times()
                if whole > self._times[1]:
                    self._cpu = max(0.0, min(100.0, 100 * (busy - self._times[0]) / (whole - self._times[1])))
                self._times, self._measured = (busy, whole), time.monotonic()
            return self._cpu

    def read(self) -> Reading:
        memory = psutil.virtual_memory()
        own_ram, own_cpu = 0.0, 0.0
        try:
            me = psutil.Process(os.getpid())
            family = [me, *me.children(recursive=True)]
        except psutil.Error, OSError:
            family = []
        alive = {}
        for process in family:
            known = self._processes.get(process.pid, process)
            alive[process.pid] = known
            try:
                own_ram += known.memory_info().rss / 1e6
                own_cpu += known.cpu_percent(None)
            except psutil.Error, OSError:
                continue
        self._processes = alive
        return Reading(
            self.cpu_percent(),
            memory.percent,
            (memory.total - memory.available) / 1024**3,
            memory.total / 1024**3,
            own_ram,
            own_cpu / (psutil.cpu_count() or 1),
        )
