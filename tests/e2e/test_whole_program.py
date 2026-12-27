"""The whole program as separate processes, started the way a user starts it."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from tests.conftest import ENGINE, MODEL, PASSWORD
from ultron.app import Application
from ultron.core.paths import MARKER
from ultron.data.database import Database

ROOT = Path(__file__).resolve().parents[2]


def environment(home):
    paths = os.pathsep.join(p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH", "")) if p)
    return {**os.environ, "ULTRON_HOME": str(home.root), "PYTHONPATH": paths}


def start(home, *args, prefix=()):
    env = environment(home)
    return subprocess.Popen([*prefix, sys.executable, "-m", "ultron", *args], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def add_engine(home):
    home.engine.mkdir(exist_ok=True)
    shutil.copy2(ENGINE, home.engine)
    shutil.copyfile(MODEL, home.models / MODEL.name)
    (home.root / MARKER).touch()
    app = Application(home)
    app.models.approve(home.models / MODEL.name)
    app.settings.update(lambda s: (setattr(s.local, "min_free_ram_mb", 256), setattr(s.local, "max_answer_tokens", 64)) and None)
    app.close()


def family(pid):
    try:
        parent = psutil.Process(pid)
        return [parent, *parent.children(recursive=True)]
    except psutil.Error:
        return []


@pytest.mark.engine
@pytest.mark.tid("T-20")
@pytest.mark.skipif(shutil.which("strace") is None, reason="needs strace")
def test_every_connection_of_a_local_session_is_recorded(home, tmp_path):
    """The operating system itself records each connection of ULTRON and all its helper programs."""
    add_engine(home)
    app = Application(home)
    app.set_mode("local")
    app.close()
    trace, report = tmp_path / "trace.txt", tmp_path / "report.json"
    process = start(home, "--self-test", str(report), prefix=("strace", "-f", "-qq", "-e", "trace=connect,sendto,sendmsg", "-o", str(trace)))
    process.communicate(timeout=280)
    result = json.loads(report.read_text(encoding="utf-8"))
    failed = [r for r in result["results"] if not r["ok"]]
    assert not failed, failed
    assert any(r["check"] == "local AI answers offline" for r in result["results"])
    lines = [line for line in trace.read_text(encoding="utf-8", errors="replace").splitlines() if "AF_INET" in line]
    outside = [line for line in lines if not re.search(r'inet_addr\("127\.0\.0\.1"\)|inet_pton\(AF_INET6, "::1"', line)]
    print(f"{len(lines)} network calls recorded, {len(outside)} to an outside address")
    assert lines, "the recording must contain the local engine connections, or it proves nothing"
    assert not outside, outside[:5]


@pytest.mark.tid("T-01", "T-08", "T-43")
def test_open_and_close_fifty_times(home, tmp_path):
    (home.root / MARKER).touch()
    app = Application(home)
    app.create_vault(PASSWORD)
    app.memories.add("survives everything")
    key = app.vault.key("database")
    app.close()
    code = (
        "import sys,time,threading\nfrom ultron.app import Application\nfrom ultron.cloud_ai.client import GateProcess\n"
        f"a=Application(); a.unlock({PASSWORD!r})\n"
        "g=GateProcess(('api.groq.com',)); g.start(); print('up', flush=True)\n"
        "i=0\nend=time.monotonic()+float(sys.argv[1])\n"
        "while time.monotonic()<end or sys.argv[2]=='kill':\n    i+=1; a.memories.add('note %d'%i)\n"
        "g.stop(); a.close()\n"
    )
    env = environment(home)
    unclean = 0
    for number in range(50):
        kill = number % 3 == 2
        process = subprocess.Popen([sys.executable, "-c", code, "0.05", "kill" if kill else "stop"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert process.stdout.readline().strip() == b"up", process.stderr.read()[-800:]
        helpers = family(process.pid)[1:]
        assert helpers, "the helper program must be running"
        if kill:
            time.sleep(0.03 * (number % 5))
            process.kill()
            unclean += 1
        process.wait(timeout=30)
        gone, alive = psutil.wait_procs(helpers, timeout=8)
        assert not alive, f"round {number}: left running: {alive}"
        if not kill and process.returncode != 0:
            raise AssertionError(process.stderr.read()[-800:])
        db = Database(home.database, key)
        assert db.healthy() and db.query("SELECT count(*) n FROM memories WHERE content='survives everything'")[0]["n"] == 1
        db.close()
    print(f"50 rounds, {unclean} of them killed without warning")


@pytest.mark.tid("T-01")
def test_second_copy_is_refused(home, tmp_path):
    (home.root / MARKER).touch()
    app = Application(home)
    out = tmp_path / "d.json"
    process = start(home, "--diagnose", str(out))
    process.communicate(timeout=60)
    assert process.returncode == 1 and "already running" in json.loads(out.read_text())["error"]
    app.close()
    process = start(home, "--diagnose", str(out))
    process.communicate(timeout=60)
    facts = json.loads(out.read_text())
    assert process.returncode == 0 and facts["vault"] == "not created" and str(home.root) not in out.read_text()


@pytest.mark.tid("T-48")
@pytest.mark.engine
def test_running_program_touches_nothing_of_jarvis(home, tmp_path):
    if shutil.which("strace") is None:
        pytest.skip("needs strace")
    (home.root / MARKER).touch()
    trace = tmp_path / "files.txt"
    process = start(home, "--diagnose", str(tmp_path / "d.json"), prefix=("strace", "-f", "-qq", "-e", "trace=openat,connect,execve", "-o", str(trace)))
    process.communicate(timeout=100)
    assert "jarvis" not in trace.read_text(errors="replace").lower()


@pytest.mark.tid("T-02")
def test_nothing_is_written_outside_the_folder(home, tmp_path):
    if shutil.which("strace") is None:
        pytest.skip("needs strace")
    (home.root / MARKER).touch()
    trace = tmp_path / "files.txt"
    process = start(home, "--self-test", str(home.temp.parent / "report.json"), prefix=("strace", "-f", "-qq", "-e", "trace=openat,mkdir,rename,unlink", "-o", str(trace)))
    process.communicate(timeout=200)
    outside = set()
    for line in trace.read_text(errors="replace").splitlines():
        found = re.search(r'openat\([^,]+, "([^"]+)", [^)]*(?:O_WRONLY|O_RDWR|O_CREAT)', line)
        if found and "ENOENT" not in line and not found[1].startswith((str(home.root), "/dev/", "/proc/", "/memfd:")):
            outside.add(found[1])
    allowed = {p for p in outside if "fontconfig" in p or "__pycache__" in p or "/.cache/" in p or p.startswith("/tmp/.X11")}
    print("written outside by system libraries:", sorted(allowed)[:5])
    assert not outside - allowed, sorted(outside - allowed)[:10]
