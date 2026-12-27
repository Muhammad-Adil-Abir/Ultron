"""The register of everything that ships with ULTRON, and the files made from it: notices, licence texts and SBOM."""

import json
import re
import shutil
import sys
import uuid
from dataclasses import dataclass
from email.parser import HeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXTS = ROOT / "packaging" / "licences"


@dataclass(frozen=True)
class Part:
    name: str
    version: str
    licence: str
    use: str
    source: str
    purl: str = ""


# Python packages that ship in the Windows folder, and why each one is there.
USES = {
    "annotated-types": "Needed by Pydantic",
    "anyio": "Needed by HTTPX",
    "certifi": "Trusted certificates for provider connections",
    "cffi": "Needed by sounddevice",
    "cryptography": "Vault and backup encryption (AES-GCM, Argon2id, HKDF)",
    "h11": "HTTP protocol, needed by HTTPX",
    "httpcore": "Needed by HTTPX",
    "httpx": "Connections to the local engine and to cloud providers",
    "idna": "Internet names, needed by HTTPX",
    "lxml": "Needed by python-docx",
    "pillow": "Reads and cleans pictures",
    "psutil": "CPU and memory readings",
    "pydantic": "Checks settings and actions",
    "pydantic_core": "Needed by Pydantic",
    "pypdfium2": "Reads PDF text, with PDFium inside",
    "PySide6_Essentials": "The interface (Qt for Python), used unchanged as separate libraries",
    "pyopen-wakeword": "Finds “Hey, ULTRON”: the TensorFlow Lite library and two feature networks. Its phrase models are not shipped",
    "python-docx": "Reads Word documents",
    "shiboken6": "Needed by Qt for Python",
    "sounddevice": "Microphone and speaker access, with PortAudio inside",
    "sqlcipher3": "Encrypted database, with SQLCipher and OpenSSL inside",
    "typing_extensions": "Needed by Pydantic",
    "typing-inspection": "Needed by Pydantic",
}
LICENCE_NAMES = {"sqlcipher3": "Zlib", "PySide6_Essentials": "LGPL-3.0-only", "shiboken6": "LGPL-3.0-only"}
OTHERS = [
    Part("llama.cpp", "1.2.0, tag b13723", "MIT", "Runs local AI models", "https://github.com/ggml-org/llama.cpp", "pkg:github/ggml-org/llama.cpp@b13723"),
    Part("cpp-httplib", "in llama.cpp", "MIT", "Local web server inside llama.cpp", "https://github.com/yhirose/cpp-httplib"),
    Part("JSON for Modern C++", "in llama.cpp", "MIT", "JSON inside llama.cpp", "https://github.com/nlohmann/json"),
    Part("miniaudio", "in llama.cpp", "MIT-0", "Sound file reading inside llama.cpp", "https://github.com/mackron/miniaudio"),
    Part("Wuffs", "in llama.cpp", "Apache-2.0 OR MIT", "Picture reading inside llama.cpp", "https://github.com/google/wuffs"),
    Part("xxHash, SHA-1 and SHA-256 helpers", "in llama.cpp", "BSD-2-Clause, public domain", "File checks inside llama.cpp", "https://github.com/ggml-org/llama.cpp/tree/master/vendor/hash"),
    Part("SQLCipher", "4.22", "BSD-3-Clause", "Database encryption, inside sqlcipher3", "https://github.com/sqlcipher/sqlcipher"),
    Part("PortAudio", "19.7", "MIT", "Sound access, inside sounddevice", "https://github.com/PortAudio/portaudio"),
    Part("PDFium", "in pypdfium2", "Apache-2.0 and BSD-3-Clause", "PDF reader, inside pypdfium2", "https://pdfium.googlesource.com/pdfium"),
    Part("OpenSSL", "in cryptography and sqlcipher3", "Apache-2.0", "Encryption building blocks", "https://www.openssl.org"),
    Part("TensorFlow Lite", "in pyopen-wakeword", "Apache-2.0", "Runs the small networks that find the phrase", "https://github.com/tensorflow/tensorflow"),
    Part("Google speech embedding model", "in pyopen-wakeword", "Apache-2.0", "Describes speech for the phrase network; converted by openWakeWord", "https://github.com/dscripka/openWakeWord"),
    Part("Inter", "6.0", "OFL-1.1", "Interface font", "https://github.com/rsms/inter"),
    Part("JetBrains Mono", "6.0", "OFL-1.1", "Interface font", "https://github.com/JetBrains/JetBrainsMono"),
    Part("Barlow and Barlow Condensed", "6.0", "OFL-1.1", "Interface fonts", "https://github.com/jpt/barlow"),
    Part("Noto Sans Bengali", "6.0", "OFL-1.1", "Bangla text", "https://github.com/notofonts/bengali"),
    Part("SmolLM2-135M-Instruct", "Q4_1 GGUF", "Apache-2.0", "Small starter model, separate download", "https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct"),
]  # fmt: skip


def packages(folder: Path) -> list[Part]:
    found = []
    for info in sorted(folder.glob("*.dist-info"), key=lambda p: p.name.lower()):
        meta = HeaderParser().parsestr((info / "METADATA").read_text(encoding="utf-8").split("\n\n")[0])
        name = meta["Name"]
        if name not in USES:
            continue
        licence = LICENCE_NAMES.get(name) or meta.get("License-Expression") or meta.get("License") or ""
        found.append(
            Part(name, meta["Version"], licence.split("\n")[0], USES[name], f"https://pypi.org/project/{name}/{meta['Version']}/", f"pkg:pypi/{name.lower()}@{meta['Version']}")
        )  # fmt: skip
    if missing := set(USES) - {p.name for p in found}:
        raise SystemExit(f"packages without a licence record: {sorted(missing)}")
    return found


def everything(folder: Path) -> list[Part]:
    python = Part(
        "Python",
        "3.14.6 (python-build-standalone)",
        "PSF-2.0",
        "Runs ULTRON",
        "https://github.com/astral-sh/python-build-standalone",
        "pkg:generic/python@3.14.6",
    )
    return [python, *packages(folder), *OTHERS]


def write_texts(folder: Path, python: Path, target: Path) -> None:
    """Every licence text goes into the package, next to the program."""
    target.mkdir(parents=True, exist_ok=True)
    for file in sorted(TEXTS.glob("*")):
        shutil.copyfile(file, target / (file.name if file.suffix else file.name + ".txt"))
    shutil.copyfile(python / "LICENSE.txt", target / "Python.txt")
    for info in folder.glob("*.dist-info"):
        meta = HeaderParser().parsestr((info / "METADATA").read_text(encoding="utf-8").split("\n\n")[0])
        if meta["Name"] not in USES:
            continue
        for file in info.rglob("*"):
            if file.is_file() and re.search(r"licen[cs]e|copying|notice|authors", file.as_posix().removeprefix(info.as_posix()), re.I):
                if "Commercial" in file.name or file.suffix == ".py":
                    continue
                name = re.sub(r"[^\w.\-]+", "_", file.relative_to(info).as_posix().replace("licenses/", ""))
                place = target / "python-packages" / meta["Name"] / (name if name.endswith((".txt", ".md", ".rst")) else name + ".txt")
                place.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, place)
    for file in (ROOT / "src" / "ultron" / "assets" / "fonts").glob("*.txt"):
        shutil.copyfile(file, target / f"Font-{file.name}")
    (target / "Qt for Python - your rights.txt").write_text(
        "ULTRON uses Qt for Python (PySide6 and Shiboken) and Qt under the GNU LGPL, version 3.\n"
        "The libraries are unchanged copies from https://pypi.org/project/PySide6-Essentials/ and are separate files in app\\packages.\n"
        "You may replace them with your own compatible build. Afterwards the program check in Settings will report the changed files.\n"
        "Source code: https://download.qt.io/official_releases/QtForPython/ and https://download.qt.io/official_releases/qt/\n"
        "The licence texts are in LGPL-3.txt and GPL-3.txt in this folder.\n",
        encoding="utf-8",
    )


def write_documents(folder: Path) -> None:
    parts = everything(folder)
    lines = [
        "# Third-party notices",
        "",
        "ULTRON ships with, or is built from, the parts below. The program parts are unchanged. The fonts were",
        "converted from WOFF2 to TTF and their family names were set, which the OFL allows. The full licence texts are in `docs/licenses` of the Windows",
        "package and in `packaging/licences` of the source code. This file is written by `tools/licences.py`.",
        "",
        "| Part | Version | Licence | Used for |",
        "|---|---|---|---|",
        *(f"| [{p.name}]({p.source}) | {p.version} | {p.licence} | {p.use} |" for p in parts),
        "",
        "Microsoft Visual C++ runtime libraries come with the Python runtime and Qt for Python, under Microsoft's redistribution terms.",
        "",
        "## Models that are not included",
        "",
        "Models you download inside ULTRON come straight from their publisher under their own licence, which is shown before the download.",
        "",
    ]
    (ROOT / "THIRD_PARTY_NOTICES.md").write_text("\n".join(lines), encoding="utf-8")
    from ultron import __version__

    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'ultron-portable-ai/' + __version__)}",
        "version": 1,
        "metadata": {"component": {"type": "application", "name": "ultron-portable-ai", "version": __version__}},
        "components": [
            {"type": "library", "name": p.name, "version": p.version, "licenses": [{"license": {"name": p.licence}}], "description": p.use,
             "externalReferences": [{"type": "website", "url": p.source}], **({"purl": p.purl} if p.purl else {})}
            for p in parts
        ],
    }  # fmt: skip
    target = ROOT / "docs" / "release" / "sbom.cdx.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(bom, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    write_documents(Path(sys.argv[1]))
