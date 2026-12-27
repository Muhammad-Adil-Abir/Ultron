"""Builds the portable Windows folder from its parts. Runs on Windows or Linux and changes nothing outside --out.

The build stops when a library is missing, when a version does not match, or when a forbidden file is found.
Pilot is switched on in the package only when its safety tests are recorded as passed on Windows binaries.
"""

import argparse
import compileall
import hashlib
import importlib.util
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pefile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from tools import licences  # noqa: E402
from ultron import __version__  # noqa: E402

PACKAGES = (
    "annotated_types", "anyio", "certifi", "cryptography", "docx", "h11", "httpcore", "httpx", "idna", "lxml", "PIL", "psutil",
    "pydantic", "pydantic_core", "pypdfium2", "pypdfium2_raw", "pypdfium2_cfg", "PySide6", "shiboken6", "sqlcipher3",
    "typing_inspection", "_sounddevice_data",
)  # fmt: skip
SINGLE = ("_cffi_backend.cp314-win_amd64.pyd", "sounddevice.py", "_sounddevice.py", "typing_extensions.py")
# From pyopen-wakeword only these files are used. Its ready-made phrase models may not be used commercially, so they never ship.
WAKE = ("lib/tensorflowlite_c.dll", "models/melspectrogram.tflite", "models/embedding_model.tflite")
QT_KEEP = re.compile(
    r"^(__init__|_config|_git_pyside_version)\.py$|^support/|^Qt(Core|Gui|Widgets|Svg)\.pyd$|^Qt6(Core|Gui|Widgets|Svg)\.dll$|^pyside6\.abi3\.dll$"
    r"|^(msvcp140|msvcp140_1|msvcp140_2|vcruntime140|vcruntime140_1)\.dll$"
    r"|^plugins/(platforms/qwindows|iconengines/qsvgicon|imageformats/(qsvg|qico|qjpeg)|styles/qmodernwindowsstyle)\.dll$"
)
RUNTIME_DROP = re.compile(
    r"^(include|libs|tcl|Scripts|Lib/(site-packages|test|idlelib|tkinter|turtledemo|ensurepip|venv|pydoc_data|lib2to3|unittest|wsgiref|_pyrepl)"
    r"|Lib/ctypes/(test|macholib)|DLLs/(_test|_ctypes_test|_tkinter|tcl86t|tk86t|_sqlite3|sqlite3\.|winsound|xx|_remote_debugging|_multiprocessing|_wmi)|BUILD$|python$)"
)
DROP = re.compile(
    r"(^|/)(__pycache__|tests?|include|includes|lib|glue|typesystems|doc|examples|isoschematron)(/|$)|\.(pyi|pyx|pxi|pxd|h|lib|pdb|c|cpp|typed)$"
    r"|^PIL/_(avif|imagingtk|imagingft|imagingcms|imagingmath|imagingmorph)\.|32bit\.dll$|-asio\.dll$|libportaudio(32bit|arm64|64bit-asio|32bit-asio|\.dylib)"
    r"|^lxml/(objectify|builder|sax)\.cp|^pypdfium2_cli"
)
SYSTEM = re.compile(
    r"^(api-ms-win-.*|kernel32|user32|gdi32|advapi32|shell32|ole32|oleaut32|ws2_32|ntdll|bcrypt|bcryptprimitives|crypt32|secur32|rpcrt4|winmm|"
    r"setupapi|cfgmgr32|imm32|dwmapi|uxtheme|version|d3d\w+|dxgi|dwrite|dcomp|dnsapi|iphlpapi|mpr|netapi32|userenv|shcore|shlwapi|wtsapi32|"
    r"comdlg32|comctl32|authz|ncrypt|pdh|powrprof|psapi|msvcrt|ucrtbase|icuuc|mscms|winspool|synchronization|normaliz|wldap32|propsys|"
    r"runtimeobject|combase|opengl32|winhttp|dbghelp|credui|ncryptprov|hid|usp10|gdiplus|windowscodecs|oleacc|wintrust|uiautomationcore)(\.dll|\.drv)$",
    re.I,
)
USER_FOLDERS = ("models", "docs/test-reports")


def fail(text: str) -> None:
    raise SystemExit(f"BUILD STOPPED: {text}")


def copy_tree(
    source: Path, target: Path, skip: re.Pattern[str] | None = None, keep: re.Pattern[str] | None = None, prefix: str = ""
) -> int:
    count = 0
    for file in sorted(source.rglob("*")):
        name = file.relative_to(source).as_posix()
        if not file.is_file() or (keep and not keep.search(name)) or (skip and skip.search(prefix + name)):
            continue
        place = target / name
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, place)
        count += 1
    return count


def compile_tree(folder: Path, *, keep_source: bool) -> None:
    """Compiled ahead of time, so nothing is written next to the program and the start from USB is quicker."""
    mode = py_compile.PycInvalidationMode.UNCHECKED_HASH
    ok = compileall.compile_dir(folder, quiet=2, legacy=not keep_source, invalidation_mode=mode, stripdir=str(folder.parent), workers=1)
    if not ok:
        fail(f"some files in {folder.name} did not compile")
    if not keep_source:
        for file in folder.rglob("*.py"):
            if file.with_suffix(".pyc").is_file():
                file.unlink()


def pilot_gate(evidence: Path | None) -> bool:
    """Every Pilot and injection test must be recorded as passed with Windows binaries."""
    if evidence is None or not evidence.is_file():
        return False
    data = json.loads(evidence.read_text(encoding="utf-8"))
    results = [r["status"] for number in ("T-38", "T-39") for r in data["tests"].get(number, [])]
    return "Windows" in data["system"] and len(results) >= 70 and set(results) == {"PASS"}


def build_launcher(out: Path, zig: list[str], work: Path) -> None:
    here = ROOT / "tools" / "launcher"
    resource = work / "launcher.res"
    subprocess.run([*zig, "rc", "/:auto-includes", "gnu", "/fo", str(resource), "--", str(here / "launcher.rc")], check=True, cwd=here)
    subprocess.run(
        [*zig, "cc", "-target", "x86_64-windows-gnu", "-municode", "-Wl,--subsystem,windows", "-Os", "-s", "-Wall", "-Wextra", "-Werror",
         str(here / "launcher.c"), str(resource), "-lshell32", "-luser32", "-o", str(out / "ULTRON.exe")],
        check=True,
    )  # fmt: skip
    for extra in out.glob("ULTRON.pdb"):
        extra.unlink()


def check_libraries(out: Path) -> dict[str, int]:
    """Every library that a program file asks for must be in the package or be part of Windows."""
    files = [p for p in out.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")]
    names = {p.name.lower() for p in files}
    missing, wrong = set(), []
    for file in files:
        pe = pefile.PE(str(file), fast_load=True)
        if pe.FILE_HEADER.Machine != 0x8664:
            wrong.append(file.name)
        pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
            name = entry.dll.decode().lower()
            if name not in names and not SYSTEM.match(name):
                missing.add(f"{file.name} needs {name}")
        pe.close()
    if missing or wrong:
        fail(f"libraries missing: {sorted(missing)}; not 64-bit: {wrong}")
    return {"program_files": len(files)}


def forbidden(out: Path) -> None:
    """Nothing private, nothing from the test environment and nothing that installs or changes Windows."""
    bad = re.compile(rb"/home/claude|gsk_[A-Za-z0-9]{20}|sk-ant-[a-z0-9]{10}|BEGIN (?:RSA |EC )?PRIVATE KEY")
    for file in out.rglob("*"):
        if file.is_file():
            if file.suffix.lower() in (".reg", ".msi", ".bat", ".ps1", ".cmd", ".vbs") or file.name.lower() in ("icuuc.dll", "mscms.dll"):
                fail(f"forbidden file {file.name}")
            if file.suffix == ".tflite" and file.name not in {Path(name).name for name in WAKE}:
                fail(f"{file.name} may not be shipped")
            if file.stat().st_size < 60_000_000 and (found := bad.search(file.read_bytes())):
                fail(f"{file.relative_to(out)} contains {found[0][:24]!r}")


def write_manifest(out: Path) -> int:
    files = {}
    for file in sorted(out.rglob("*")):
        name = file.relative_to(out).as_posix()
        if file.is_file() and name != "MANIFEST.json" and not name.startswith(tuple(f + "/" for f in USER_FOLDERS)):
            with file.open("rb") as handle:
                files[name] = hashlib.file_digest(handle, "sha256").hexdigest()
    (out / "MANIFEST.json").write_text(json.dumps({"version": __version__, "files": files}, indent=0), encoding="utf-8")
    return len(files)


def make_zip(out: Path, target: Path, only: str = "", without: str = "") -> str:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for file in sorted(out.rglob("*")):
            name = file.relative_to(out).as_posix()
            if file.is_file() and name.startswith(only) and not (without and name.startswith(without)):
                entry = zipfile.ZipInfo(f"ULTRON/{name}", time.gmtime()[:6])
                entry.compress_type = zipfile.ZIP_STORED if file.suffix == ".gguf" else zipfile.ZIP_DEFLATED
                archive.writestr(entry, file.read_bytes())
    with target.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True, help="folder of the Windows Python runtime")
    parser.add_argument("--packages", type=Path, required=True, help="folder with the installed Windows packages")
    parser.add_argument("--engine", type=Path, required=True, help="llama-server.exe")
    parser.add_argument("--engine-version", required=True)
    parser.add_argument("--model", type=Path, help="small starter model")
    parser.add_argument("--evidence", type=Path, help="test evidence that decides whether Pilot is available")
    parser.add_argument("--zig", default=f"{sys.executable} -m ziglang")
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    for name in ("python", "packages", "engine", "model", "evidence", "out"):  # helpers run in other folders
        if value := getattr(options, name):
            setattr(options, name, value.resolve())
    out, work = options.out / "ULTRON", options.out / "work"
    shutil.rmtree(options.out, ignore_errors=True)
    work.mkdir(parents=True)
    out.mkdir()

    if not options.python.joinpath("python314.dll").is_file() or sys.version_info[:2] != (3, 14):
        fail("this script and the runtime must both be Python 3.14")

    copy_tree(options.python, out / "app" / "python", skip=RUNTIME_DROP)
    for file in (out / "app" / "python").rglob("__pycache__"):
        shutil.rmtree(file)
    target = out / "app" / "packages"
    for name in PACKAGES:
        if not (options.packages / name).is_dir():
            fail(f"package {name} is missing")
        copy_tree(options.packages / name, target / name, skip=DROP, keep=QT_KEEP if name == "PySide6" else None, prefix=name + "/")
    for name in WAKE:
        place = target / "pyopen_wakeword" / name
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(options.packages / "pyopen_wakeword" / name, place)
    for name in SINGLE:
        shutil.copyfile(options.packages / name, target / name)
    for name in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll"):  # needed by libraries outside the Qt folder
        shutil.copyfile(options.packages / "PySide6" / name, out / "app" / "python" / name)
    for library in (target / "shiboken6").glob("*.dll"):
        if re.match(r"(concrt|vcamp|vccorlib|vcomp)", library.name):
            library.unlink()

    own = out / "app" / "lib" / "ultron"
    copy_tree(ROOT / "src" / "ultron", own, skip=re.compile(r"(^|/)__pycache__(/|$)"))
    gate = pilot_gate(options.evidence)
    (own / "build_info.py").write_text(
        '"""Facts about this build, written by tools/build_windows.py from real test results."""\n\n'
        f"PILOT_GATE_PASSED = {gate}\nBUILD_DATE = {time.strftime('%Y-%m-%d')!r}\nENGINE_BUILD = {options.engine_version!r}\n",
        encoding="utf-8",
    )
    (out / "app" / "python" / "python314._pth").write_text("Lib\nDLLs\n..\\lib\n..\\packages\n", encoding="utf-8")
    for folder, keep in ((out / "app" / "python" / "Lib", False), (target, False), (own, True)):
        compile_tree(folder, keep_source=keep)
    if (out / "app" / "python" / "Lib" / "os.pyc").read_bytes()[:4] != importlib.util.MAGIC_NUMBER:
        fail("compiled files have the wrong format")

    (out / "engine").mkdir()
    shutil.copyfile(options.engine, out / "engine" / "llama-server.exe")
    (out / "models").mkdir()
    if options.model:
        shutil.copyfile(options.model, out / "models" / options.model.name)
    build_launcher(out, options.zig.split(), work)
    (out / "ultron.portable").write_text("This file marks the ULTRON folder. Please keep it.\n", encoding="utf-8")

    docs = out / "docs"
    for name in ("user-manual/english", "user-manual/bangla", "release"):
        source = ROOT / "docs" / name
        if source.is_dir():
            copy_tree(source, docs / name)
    for name in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md", "CHANGELOG.md"):
        if (ROOT / name).is_file():
            shutil.copyfile(ROOT / name, docs / name)
    if (ROOT / "packaging" / "READ ME FIRST.txt").is_file():
        shutil.copyfile(ROOT / "packaging" / "READ ME FIRST.txt", out / "READ ME FIRST.txt")
    licences.write_texts(options.packages, options.python, docs / "licenses")

    facts = check_libraries(out)
    forbidden(out)
    count = write_manifest(out)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    app_zip = options.out / f"ULTRON-{__version__}-windows-x64.zip"
    sums = {app_zip.name: make_zip(out, app_zip, without="models/")}
    if options.model:
        model_zip = options.out / f"ULTRON-{__version__}-starter-model.zip"
        sums[model_zip.name] = make_zip(out, model_zip, only="models/")
    (options.out / "SHA256SUMS.txt").write_text("".join(f"{h}  {n}\n" for n, h in sums.items()), encoding="utf-8")
    shutil.rmtree(work)
    report = {
        "version": __version__,
        "files": count,
        "size_mb": round(size / 1e6, 1),
        "pilot_available": gate,
        **facts,
        "zips_mb": {n: round((options.out / n).stat().st_size / 1e6, 1) for n in sums},
    }
    (options.out / "build-report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))  # noqa: T201


if __name__ == "__main__":
    os.environ["SOURCE_DATE_EPOCH"] = str(int(time.time()))
    main()
