"""Measures start time, idle use and local AI speed, and writes the raw numbers.

python tools/benchmark.py HOME ENGINE MODEL REPORT.json
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ultron.app import Application  # noqa: E402
from ultron.core.paths import MARKER, AppPaths  # noqa: E402
from ultron.core.types import CancelToken  # noqa: E402
from ultron.local_ai.benchmark import run_benchmark  # noqa: E402

START = """
import sys, time, os
began = float(os.environ["BEGAN"])
from PySide6.QtWidgets import QApplication
from ultron.app import Application
from ultron.interface import theme
from ultron.interface.main_window import MainWindow
a = Application(); q = QApplication([]); q.setStyle("Fusion"); theme.load_fonts(); w = MainWindow(a); w.show()
for _ in range(5): q.processEvents()
print("shown", time.time() - began, flush=True)
import psutil
me = psutil.Process(); end = time.time() + 12; me.cpu_percent()
while time.time() < end:
    q.processEvents(); time.sleep(0.005)
print("idle", me.cpu_percent() / (psutil.cpu_count() or 1), me.memory_info().rss / 1e6, flush=True)
w.closing = True; a.close(); os._exit(0)
"""


def starts(home: Path, count: int = 5) -> dict[str, object]:
    times, idle = [], (0.0, 0.0)
    for number in range(count):
        env = {
            **os.environ,
            "ULTRON_HOME": str(home),
            "PYTHONPATH": str(ROOT / "src"),
            "BEGAN": str(time.time()),
            "QT_QPA_PLATFORM": "offscreen",
        }
        process = subprocess.Popen([sys.executable, "-c", START], env=env, stdout=subprocess.PIPE, text=True)
        assert process.stdout is not None
        times.append(round(float(process.stdout.readline().split()[1]), 2))
        if number == count - 1:
            words = process.stdout.readline().split()
            idle = (float(words[1]), float(words[2]))
        else:
            process.kill()
        process.wait()
    return {"start_to_window_s": times, "idle_cpu_percent": round(idle[0], 2), "idle_memory_mb": round(idle[1], 1)}


def main() -> None:
    home, engine, model, target = (Path(a) for a in sys.argv[1:5])
    paths = AppPaths(home).prepare()
    (home / MARKER).touch()
    (home / "engine").mkdir(exist_ok=True)
    shutil.copyfile(engine, home / "engine" / engine.name)
    (home / "engine" / engine.name).chmod(0o755)
    shutil.copyfile(model, paths.models / model.name)
    program = starts(home)
    app = Application(paths)
    app.settings.update(lambda s: setattr(s.local, "min_free_ram_mb", 256))
    app.models.approve(paths.models / model.name)
    report = run_benchmark(app.local, CancelToken(), lambda text: print(text, flush=True))  # noqa: T201
    began = time.perf_counter()
    app.create_vault("benchmark only 4417")
    vault = round(time.perf_counter() - began, 2)
    app.close()
    data = {
        "place": "development workspace, not the user's PC",
        "system": platform.platform(),
        "cores": psutil.cpu_count(logical=False),
        "threads": psutil.cpu_count(),
        "memory_gb": round(psutil.virtual_memory().total / 1024**3, 1),
        "program": {**program, "create_vault_s": vault},
        "local_ai": json.loads(json.dumps(report, default=vars)),
    }
    target.write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(report.text())  # noqa: T201
    print(json.dumps(data["program"]))  # noqa: T201


if __name__ == "__main__":
    main()
