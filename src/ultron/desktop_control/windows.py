"""Windows implementation. It uses documented Windows calls only, never a command line or a shell script."""

# mypy: disable-error-code="attr-defined,unused-ignore"
import ctypes
import logging
import os
import subprocess
import threading
import uuid
import winreg
from ctypes import wintypes
from pathlib import Path
from typing import Any

from ultron.core.child import clean_env
from ultron.desktop_control.system import AppEntry, Window, program_of

log = logging.getLogger(__name__)
user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
ole32 = ctypes.OleDLL("ole32")
WM_CLOSE = 0x0010
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
shell32.ShellExecuteW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int]
shell32.ShellExecuteW.restype = ctypes.c_void_p


class GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> GUID:
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class _FileInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("path", wintypes.LPCWSTR), ("handle", wintypes.HANDLE), ("subject", ctypes.c_void_p)]


class _TrustData(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("policy", ctypes.c_void_p),
        ("sip", ctypes.c_void_p),
        ("ui", wintypes.DWORD),
        ("revocation", wintypes.DWORD),
        ("union", wintypes.DWORD),
        ("file", ctypes.POINTER(_FileInfo)),
        ("action", wintypes.DWORD),
        ("state", wintypes.HANDLE),
        ("url", wintypes.LPCWSTR),
        ("flags", wintypes.DWORD),
        ("context", wintypes.DWORD),
        ("signature", ctypes.c_void_p),
    ]


def _method(pointer: Any, index: int, *types: Any) -> Any:
    """Call a COM method by its position in the interface table."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])


def read_shortcut(path: Path) -> tuple[str, str]:
    """Target and arguments of a .lnk file, read with the Windows Shell without starting anything."""
    ole32.CoInitialize(None)
    link, storage = ctypes.c_void_p(), ctypes.c_void_p()
    shell_link, i_link = GUID.of("00021401-0000-0000-C000-000000000046"), GUID.of("000214F9-0000-0000-C000-000000000046")
    i_file = GUID.of("0000010B-0000-0000-C000-000000000046")
    try:
        ole32.CoCreateInstance(ctypes.byref(shell_link), None, 1, ctypes.byref(i_link), ctypes.byref(link))
        _method(link, 0, ctypes.c_void_p, ctypes.c_void_p)(link, ctypes.byref(i_file), ctypes.byref(storage))
        _method(storage, 5, wintypes.LPCWSTR, wintypes.DWORD)(storage, str(path), 0)
        target, arguments = ctypes.create_unicode_buffer(1024), ctypes.create_unicode_buffer(1024)
        _method(link, 3, wintypes.LPWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)(link, target, 1024, None, 0)
        _method(link, 10, wintypes.LPWSTR, ctypes.c_int)(link, arguments, 1024)
        return os.path.expandvars(target.value), arguments.value
    finally:
        for item in (storage, link):
            if item:
                ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                    ctypes.cast(item, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][2]
                )(item)
        ole32.CoUninitialize()


class WindowsSystem:
    def __init__(self) -> None:
        self._apps: list[AppEntry] | None = None
        self._lock = threading.Lock()

    # Finding programs ------------------------------------------------------------------------------
    def apps(self) -> list[AppEntry]:
        with self._lock:
            if self._apps is None:
                self._apps = self._scan()
            return self._apps

    def _scan(self) -> list[AppEntry]:
        found: dict[str, AppEntry] = {}
        for base in (os.environ.get("PROGRAMDATA", ""), os.environ.get("APPDATA", "")):
            menu = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            if not base or not menu.is_dir():
                continue
            for item in menu.rglob("*.lnk"):
                try:
                    target, arguments = read_shortcut(item)
                except OSError:
                    continue
                # A shortcut that passes arguments could make a trusted program do something else.
                if target.lower().endswith(".exe") and not arguments.strip() and Path(target).is_file():
                    found.setdefault(item.stem.casefold(), AppEntry(item.stem, target, "Start menu"))
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            self._app_paths(root, found)
        system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        for name, file in (
            ("Notepad", "notepad.exe"),
            ("Calculator", "calc.exe"),
            ("Paint", "mspaint.exe"),
            ("File Explorer", "explorer.exe"),
            ("WordPad", "write.exe"),
            ("Task Manager", "taskmgr.exe"),
        ):
            path = next((p for p in (system / file, system / "System32" / file) if p.is_file()), None)
            if path:
                found.setdefault(name.casefold(), AppEntry(name, str(path), "Windows"))
        return sorted(found.values(), key=lambda a: a.name.casefold())

    @staticmethod
    def _app_paths(root: int, found: dict[str, AppEntry]) -> None:
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, index)
                    try:
                        with winreg.OpenKey(key, name) as entry:
                            path = os.path.expandvars(str(winreg.QueryValueEx(entry, "")[0]).strip('"'))
                    except OSError:
                        continue
                    if path.lower().endswith(".exe") and Path(path).is_file():
                        found.setdefault(Path(name).stem.casefold(), AppEntry(Path(name).stem, path, "Registered program"))
        except OSError:
            return

    # Acting ----------------------------------------------------------------------------------------
    def launch_app(self, app: AppEntry) -> int | None:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "ULTRON", "QT_"))}
        process = subprocess.Popen(
            [app.path],
            cwd=str(Path(app.path).parent),
            env=env or clean_env(),
            close_fds=True,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
        )
        return process.pid

    @staticmethod
    def _open(target: str) -> None:
        code = shell32.ShellExecuteW(None, "open", target, None, None, 1) or 0
        if code <= 32:
            raise OSError(f"Windows could not open it (code {code})")

    def open_path(self, path: str) -> None:
        self._open(path)

    def open_url(self, url: str) -> bool:
        if not url.startswith(("http://", "https://", "ms-settings:")):
            raise OSError("address type not allowed")
        self._open(url)
        return True

    # Windows on screen -----------------------------------------------------------------------------
    def windows(self) -> list[Window]:
        found: list[Window] = []

        def visit(handle: int, _: int) -> bool:
            length = user32.GetWindowTextLengthW(handle)
            if length and user32.IsWindowVisible(handle):
                title = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(handle, title, length + 1)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                found.append(Window(int(handle), title.value, int(pid.value)))
            return True

        user32.EnumWindows(WNDENUMPROC(visit), 0)
        return found

    def close_window(self, window: Window) -> None:
        if not user32.PostMessageW(window.handle, WM_CLOSE, 0, 0):
            raise OSError(ctypes.get_last_error(), "the window did not accept the close request")

    def program_of(self, pid: int) -> str:
        return program_of(pid)

    # Checks ----------------------------------------------------------------------------------------
    def resolve_link(self, path: Path) -> Path | None:
        if path.suffix.lower() != ".lnk":
            return path
        try:
            target, arguments = read_shortcut(path)
        except OSError:
            return None
        return Path(target) if target and not arguments.strip() else None

    def signature(self, path: Path) -> str:
        try:
            trust = ctypes.WinDLL("wintrust")
            info = _FileInfo(ctypes.sizeof(_FileInfo), str(path), None, None)
            data = _TrustData()
            data.size, data.ui, data.revocation, data.union = ctypes.sizeof(_TrustData), 2, 0, 1
            data.file, data.action, data.flags = ctypes.pointer(info), 1, 0x1010  # verify, without going online
            policy = GUID.of("00AAC56B-CD44-11d0-8CC2-00C04FC295EE")
            result = trust.WinVerifyTrust(None, ctypes.byref(policy), ctypes.byref(data)) & 0xFFFFFFFF
            data.action = 2
            trust.WinVerifyTrust(None, ctypes.byref(policy), ctypes.byref(data))
        except OSError:
            return "Signature could not be checked"
        if result == 0:
            return "Signed, and the signature is valid"
        if result != 0x800B0100:
            return "The signature is not valid"
        # Windows signs most of its own programs in a separate list, and only administrators can change this folder.
        system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")).resolve()
        return "Part of Windows" if path.resolve().is_relative_to(system) else "Not signed by any publisher"
