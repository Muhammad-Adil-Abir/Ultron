"""The finished Windows folder, started through ULTRON.exe. Set ULTRON_TEST_PACKAGE to the folder made by tools/build_windows.py."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from ultron.security.integrity import check_program

PACKAGE = Path(os.environ.get("ULTRON_TEST_PACKAGE", "/nonexistent"))
pytestmark = pytest.mark.skipif(sys.platform != "win32" or not PACKAGE.is_dir(), reason="needs Windows and a built package")


def copy(target):
    """shutil.copytree uses a Windows function that Wine lacks, so files are copied one by one."""
    for file in PACKAGE.rglob("*"):
        if file.is_file():
            place = target / file.relative_to(PACKAGE)
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, place)
    return target


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return copy(tmp_path_factory.mktemp("p") / "আমার ফোল্ডার 1" / "ULTRON")


def run(folder, *args, seconds=250):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "ULTRON"))}
    return subprocess.run([str(folder / "ULTRON.exe"), *args], env=env, timeout=seconds, cwd=str(folder.anchor)).returncode


@pytest.mark.tid("T-44", "T-02")
def test_everything_works_from_the_packaged_program(folder, tmp_path):
    """No Python, no settings and no library from outside the folder are used."""
    report = tmp_path / "report.json"
    before = set(psutil.pids())
    assert run(folder, "--self-test", str(report)) == 0
    result = json.loads(report.read_text(encoding="utf-8"))
    assert not [r for r in result["results"] if not r["ok"]] and result["total"] >= 25
    print(f"{result['passed']} of {result['total']} checks passed on {result['facts']['system']}")
    time.sleep(2)
    left = []
    for pid in set(psutil.pids()) - before:
        try:
            left.append(" ".join(psutil.Process(pid).cmdline()))
        except (psutil.Error, OSError):
            continue
    assert not [c for c in left if "ULTRON" in c or "llama-server" in c]


@pytest.mark.tid("T-02")
def test_nothing_was_written_into_the_program_folders(folder):
    report = check_program(folder, full=True)
    assert report.ok, (report.changed, report.missing, report.unexpected)


@pytest.mark.tid("T-02")
def test_the_folder_can_move(folder, tmp_path):
    moved = tmp_path / "Other place"
    moved.mkdir()
    folder.rename(moved / "ULTRON")
    try:
        assert run(moved / "ULTRON", "--diagnose", str(tmp_path / "d.json"), seconds=60) == 0
        facts = json.loads((tmp_path / "d.json").read_text(encoding="utf-8"))
        assert facts["vault"] == "locked" and facts["local_model"] and facts["engine_status"] == "Sleeping"
    finally:
        (moved / "ULTRON").rename(folder)


@pytest.mark.tid("T-43", "T-46")
def test_changed_and_planted_files_are_reported(folder):
    file = folder / "app" / "lib" / "ultron" / "core" / "netguard.py"
    original = file.read_bytes()
    planted = [folder / "version.dll", folder / "engine" / "extra.dll"]
    try:
        file.write_bytes(original + b"\n# changed")
        for p in planted:
            p.write_bytes(b"MZ")
        report = check_program(folder)
        assert report.changed == ["app/lib/ultron/core/netguard.py"] and sorted(report.unexpected) == ["engine/extra.dll", "version.dll"]
    finally:
        file.write_bytes(original)
        for p in planted:
            p.unlink()


@pytest.mark.tid("T-05")
def test_program_asks_for_no_special_rights(folder):
    raw = (folder / "ULTRON.exe").read_bytes()
    assert b'level="asInvoker"' in raw and b"requireAdministrator" not in raw and b"highestAvailable" not in raw
