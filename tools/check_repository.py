"""Looks for keys, private paths, large files, copied assets and missing documents before anything is published."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".git", ".venv", ".mypy_cache", ".ruff_cache", ".pytest_cache", ".hypothesis", "__pycache__", "dist", "build"}
NEEDED = (
    "README.md", "INSTALLATION.md", "LICENSE", ".env.example", ".gitattributes", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "THIRD_PARTY_NOTICES.md", ".gitignore",
    "docs/architecture/ARCHITECTURE.md", "docs/developer/DEVELOPER_GUIDE.md", "docs/security/THREAT_MODEL.md", "docs/security/PRIVACY.md",
    "docs/release/LICENSE_DECISION.md", "docs/release/RELEASE_CHECKLIST.md", "docs/release/sbom.cdx.json", "docs/testing/TEST_REPORT.md",
    "docs/user-manual/english/manual.md", "docs/user-manual/bangla/manual.md", "docs/user-manual/english/troubleshooting.md",
    "docs/user-manual/bangla/troubleshooting.md", "packaging/requirements-windows.txt",
)  # fmt: skip
SECRETS = {
    "Groq key": r"gsk_[A-Za-z0-9]{40,}",
    "OpenAI key": r"sk-(?:proj-)?[A-Za-z0-9_-]{40,}",
    "Anthropic key": r"sk-ant-api\d\d-[A-Za-z0-9_-]{60,}",
    "Google key": r"AIza[0-9A-Za-z_-]{35}(?![0-9A-Za-z_-])",
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{36,}",
    "AWS key": r"AKIA(?!IOSFODNN7EXAMPLE)[0-9A-Z]{16}",
    "private key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
}
PRIVATE = r"[A-Z]:\\Users\\(?!You|Me|Someone|Public)[A-Za-z]+|/home/(?!claude\b)[a-z]+/|/Users/(?!someone)[a-z]+/|/home/claude"
KNOWN_TEST_VALUES = {"tests/unit/test_core.py", "tools/check_repository.py", "tools/build_windows.py"}
BIG = 6_000_000


def files() -> list[Path]:
    return [p for p in ROOT.rglob("*") if p.is_file() and not SKIP & set(p.relative_to(ROOT).parts) and ".egg-info" not in str(p)]


def main() -> int:
    problems = []
    for file in files():
        name = file.relative_to(ROOT).as_posix()
        if file.stat().st_size > BIG:
            problems.append(f"{name}: larger than {BIG // 1_000_000} MB")
        if name != "tests/data/wake.zip" and file.suffix.lower() in (".gguf", ".exe", ".dll", ".pyd", ".ubk", ".db", ".pem", ".zip"):
            problems.append(f"{name}: this kind of file does not belong in the repository")
        if file.suffix.lower() in (".png", ".ico", ".ttf", ".pdf"):
            data = file.read_bytes().decode("latin-1")
        else:
            data = re.sub(r"base64,[A-Za-z0-9+/=]+", "", file.read_text(encoding="utf-8", errors="replace"))
        for kind, pattern in SECRETS.items():
            if name not in KNOWN_TEST_VALUES and re.search(pattern, data):
                problems.append(f"{name}: looks like a {kind}")
        if name not in KNOWN_TEST_VALUES and (found := re.search(PRIVATE, data)):
            problems.append(f"{name}: private path {found[0]}")
        if name.startswith("src/") and re.search(r"\b(?:marvel|avengers|tony stark|jarvis)\b", data, re.I):
            problems.append(f"{name}: names a character or product of others")
    problems += [f"{name} is missing" for name in NEEDED if not (ROOT / name).is_file()]
    for file in ROOT.rglob("*.md"):
        if SKIP & set(file.relative_to(ROOT).parts):
            continue
        for link in re.findall(r"\]\((?!https?:|#|mailto:)([^)#]+)", file.read_text(encoding="utf-8")):
            if not (file.parent / link).exists() and link != "../../releases":  # that one works on GitHub
                problems.append(f"{file.relative_to(ROOT).as_posix()}: broken link {link}")
    print("\n".join(problems) or f"{len(files())} files checked, nothing found")  # noqa: T201
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
