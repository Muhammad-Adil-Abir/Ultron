"""Starts helper programs that cannot outlive ULTRON, with a clean environment and no console window."""

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
_job: Any = None
KEEP_ENV = (
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "PATH",
    "PATHEXT",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
    "HOME",
    "USERPROFILE",
    "LD_LIBRARY_PATH",
    "WINEPREFIX",
    "WINEDEBUG",
    "DISPLAY",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
)


def _windows_job(memory_mb: int = 0) -> Any:
    """A Windows job object that ends every helper when ULTRON ends, even after a crash.

    With `memory_mb` a separate job is made that also limits how much memory the helper may use.
    """
    global _job
    if sys.platform != "win32":
        return None
    if _job is not None and not memory_mb:
        return _job
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("Basic", Basic),
            ("Io", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    handle = kernel.CreateJobObjectW(None, None)
    limits = Extended()
    limits.Basic.LimitFlags = 0x2000  # end every process in the job when the job closes
    if memory_mb:
        limits.Basic.LimitFlags |= 0x100
        limits.ProcessMemoryLimit = memory_mb * 1024 * 1024
    if not handle or not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        log.warning("job object unavailable: %s", ctypes.get_last_error())
        return None
    if memory_mb:
        return kernel, handle
    _job = (kernel, handle)
    return _job


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Helpers never inherit API keys or proxy settings from the user's environment."""
    env = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
    env.update(extra or {})
    return env


def spawn(command: list[str], *, env: dict[str, str] | None = None, cwd: Path | None = None, memory_mb: int = 0, **kwargs: Any) -> Any:
    options: dict[str, Any] = {"env": clean_env(env), "cwd": str(cwd) if cwd else None, **kwargs}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    process: Any = subprocess.Popen(command, **options)
    if sys.platform == "win32" and (job := _windows_job(memory_mb)):
        kernel, handle = job
        if not kernel.AssignProcessToJobObject(handle, int(process._handle)):
            log.warning("could not add helper to the job object")
        process.ultron_job = job  # keeps the job open for as long as the helper object lives
    return process


def python_role(module: str) -> list[str]:
    """Command that runs one ULTRON helper module with the same bundled Python."""
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() != "python.exe":
        # The program itself runs as ULTRON.exe or pythonw.exe; helpers talk over pipes, which need python.exe.
        exe = next((p for p in (Path(sys.base_prefix) / "python.exe", exe.with_name("python.exe")) if p.is_file()), exe)
    return [
        str(exe),
        "-I",
        "-B",
        "-X",
        "utf8",
        "-c",
        f"import sys; sys.path[:0]={_import_path()!r}; from {module} import main; sys.exit(main())",
    ]


def _import_path() -> list[str]:
    import ultron

    package = Path(ultron.__file__).resolve().parent.parent
    extra = [p for p in sys.path if p and ("site-packages" in p or os.sep + "app" + os.sep in p)]
    return list(dict.fromkeys([str(package), *extra]))


def stop(process: Any, *, grace: float = 3.0) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(grace)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(5)
