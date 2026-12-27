"""The real Windows calls. These run only on Windows, or with Windows binaries under Wine."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

import psutil

from tests.security.test_desktop import Asked
from ultron.core.child import python_role, spawn
from ultron.desktop_control.actions import CloseApp, Level, OpenApp, OpenFile, Origin
from ultron.desktop_control.windows import GUID, WindowsSystem, _method, ole32, read_shortcut


def make_shortcut(path, target, arguments=""):
    ole32.CoInitialize(None)
    link, storage = ctypes.c_void_p(), ctypes.c_void_p()
    ids = [GUID.of(g) for g in ("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046", "0000010B-0000-0000-C000-000000000046")]
    ole32.CoCreateInstance(ctypes.byref(ids[0]), None, 1, ctypes.byref(ids[1]), ctypes.byref(link))
    _method(link, 20, wintypes.LPCWSTR)(link, str(target))
    _method(link, 11, wintypes.LPCWSTR)(link, arguments)
    _method(link, 0, ctypes.c_void_p, ctypes.c_void_p)(link, ctypes.byref(ids[2]), ctypes.byref(storage))
    _method(storage, 6, wintypes.LPCWSTR, wintypes.BOOL)(storage, str(path), True)


@pytest.fixture
def windows():
    return WindowsSystem()


NOTEPAD = Path(os.environ["SYSTEMROOT"]) / "notepad.exe"


@pytest.mark.tid("T-37")
def test_real_shortcuts(windows, tmp_path):
    make_shortcut(tmp_path / "Notes.lnk", NOTEPAD)
    assert read_shortcut(tmp_path / "Notes.lnk")[0].lower() == str(NOTEPAD).lower()
    assert windows.resolve_link(tmp_path / "Notes.lnk") == Path(read_shortcut(tmp_path / "Notes.lnk")[0])
    make_shortcut(tmp_path / "Evil.lnk", NOTEPAD, "/hidden instruction")
    assert windows.resolve_link(tmp_path / "Evil.lnk") is None
    (tmp_path / "Broken.lnk").write_bytes(b"not a shortcut")
    assert windows.resolve_link(tmp_path / "Broken.lnk") is None
    assert windows.resolve_link(tmp_path / "plain.txt") == tmp_path / "plain.txt"


@pytest.mark.tid("T-37")
def test_shortcut_with_arguments_is_refused_by_the_pipeline(make_app, windows, tmp_path):
    app = make_app(system=windows)
    make_shortcut(tmp_path / "Evil.lnk", NOTEPAD, "/hidden instruction")
    ask = Asked()
    outcome = app.actions.run(OpenFile(path=str(tmp_path / "Evil.lnk")), Origin.TYPED, ask)
    assert not outcome.ok and outcome.level is Level.REFUSED and not ask


@pytest.mark.tid("T-36", "T-29")
def test_open_and_close_a_real_program(make_app, windows):
    app = make_app(system=windows)
    app.actions.verify_seconds = 20
    assert "Notepad" in [a.name for a in windows.apps()]
    ask = Asked()
    outcome = app.actions.run(OpenApp(name="Notepad"), Origin.TYPED, ask)
    assert outcome.ok and outcome.verified and ask[0].target.value.lower().endswith("notepad.exe"), outcome
    assert any("notepad" in w.title.lower() for w in windows.windows())
    outcome = app.actions.run(CloseApp(name="notepad"), Origin.TYPED, ask)
    assert outcome.ok and not any("notepad" in w.title.lower() for w in windows.windows()), outcome
    assert app.actions.run(CloseApp(name="notepad"), Origin.TYPED, ask).message.startswith("I do not see")


@pytest.mark.tid("T-37")
def test_publisher(windows, tmp_path):
    (tmp_path / "fake.exe").write_bytes(NOTEPAD.read_bytes())
    assert windows.signature(tmp_path / "fake.exe") in ("Not signed by any publisher", "Signature could not be checked", "The signature is not valid")
    assert windows.signature(NOTEPAD) in ("Part of Windows", "Signed, and the signature is valid", "Signature could not be checked", "The signature is not valid")


@pytest.mark.tid("T-01")
def test_helpers_end_with_ultron():
    """A program that starts a helper and is then killed: Windows itself must end the helper."""
    code = (
        "import sys,time\nfrom ultron.core.child import spawn, python_role\n"
        "p=spawn([sys.executable,'-c','import time; time.sleep(120)'])\nprint(p.pid,flush=True)\ntime.sleep(120)\n"
    )
    import subprocess

    parent = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, env=dict(os.environ))
    helper = int(parent.stdout.readline())
    assert psutil.pid_exists(helper)
    parent.kill()
    parent.wait()
    end = time.monotonic() + 10
    while psutil.pid_exists(helper) and time.monotonic() < end:
        time.sleep(0.1)
    assert not psutil.pid_exists(helper)


def test_helper_memory_limit():
    import subprocess

    process = spawn([sys.executable, "-c", "x=[bytearray(50_000_000) for _ in range(20)]; print('too much')"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, memory_mb=300)
    out = process.communicate(timeout=60)[0]
    on_wine = hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")
    if on_wine and b"too much" in out:
        pytest.skip("Wine does not enforce the memory limit of a job")
    assert b"too much" not in out
    assert python_role("x")[0].lower().endswith("python.exe")


@pytest.mark.tid("T-05")
def test_no_administrator_rights_are_requested():
    source = Path(__file__).resolve().parents[2]
    manifest = (source / "tools" / "launcher" / "launcher.manifest").read_text(encoding="utf-8")
    assert 'level="asInvoker"' in manifest and "requireAdministrator" not in manifest
    for file in (source / "src").rglob("*.py"):
        assert "runas" not in file.read_text(encoding="utf-8").lower(), file
