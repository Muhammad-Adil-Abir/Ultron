"""The document reader: a separate process that opens one untrusted file, returns plain text and exits.

It has no network at all, limited memory and a time limit set by its parent. Macros, scripts, links and
embedded files are never run or followed.
"""

import base64
import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

from ultron.core import netguard

MAX_FILE = 200 * 1024 * 1024
MAX_TEXT = 20_000_000
MAX_PAGES = 5000
MAX_PIXELS = 60_000_000
IMAGE_SIDE = 1568
TEXT_TYPES = {
    ".txt",
    ".md",
    ".csv",
    ".log",
    ".json",
    ".xml",
    ".html",
    ".htm",
    ".css",
    ".yaml",
    ".yml",
    ".ini",
    ".toml",
    ".sql",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".go",
    ".rs",
    ".php",
    ".rb",
    ".kt",
    ".swift",
    ".sh",
    ".ps1",
    ".bat",
    ".tex",
    ".rst",
}


class Refused(Exception):
    pass


def read_pdf(path: Path) -> list[str]:
    import pypdfium2 as pdfium

    with path.open("rb") as handle:
        if b"%PDF-" not in handle.read(1024):
            raise Refused("This file is named PDF, but it is not a PDF.")
    try:
        document = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as exc:
        raise Refused("This PDF is protected by a password." if "password" in str(exc).lower() else "This PDF is damaged.") from exc
    try:
        if len(document) > MAX_PAGES:
            raise Refused(f"This PDF has more than {MAX_PAGES} pages.")
        pages, total = [], 0
        for index in range(len(document)):
            page = document[index]
            words = page.get_textpage()
            text = words.get_text_bounded().replace("\r\n", "\n").replace("\ufffe", "-")
            words.close()
            page.close()
            total += len(text)
            if total > MAX_TEXT:
                raise Refused("This PDF holds too much text.")
            pages.append(text)
        return pages
    finally:
        document.close()


def check_zip(path: Path) -> None:
    """Refuse archives built to fill memory or disk when opened."""
    try:
        with zipfile.ZipFile(path) as archive:
            items = archive.infolist()
            if len(items) > 5000 or "word/document.xml" not in archive.namelist():
                raise Refused("This is not a normal Word document.")
            total = sum(i.file_size for i in items)
            if total > 300 * 1024 * 1024 or any(i.file_size > 1_000_000 and i.file_size > 200 * max(i.compress_size, 1) for i in items):
                raise Refused("This document expands to an unsafe size.")
    except zipfile.BadZipFile as exc:
        raise Refused("This Word document is damaged.") from exc


def read_docx(path: Path) -> list[str]:
    check_zip(path)
    import docx
    from docx.table import Table

    document = docx.Document(str(path))
    parts: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = list(dict.fromkeys(cell.text.strip().replace("\n", " ") for cell in row.cells))
                parts.append(" | ".join(cells))
            parts.append("")
        elif block.text.strip():
            parts.append(block.text)
    text = "\n".join(parts)
    if len(text) > MAX_TEXT:
        raise Refused("This document holds too much text.")
    return [text]


def read_text(path: Path) -> list[str]:
    data = path.read_bytes()
    if len(data) > MAX_TEXT:
        raise Refused("This text file is too large.")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", "replace")
    else:
        if b"\x00" in data[:65536]:
            raise Refused("This file is not plain text.")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
    return [text.replace("\r\n", "\n")]


def read_image(data: bytes) -> dict[str, Any]:
    """Decode, shrink and re-encode. This also removes location and camera details from photos."""
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP", "BMP", "GIF"]) as source:
            if source.width * source.height > MAX_PIXELS or min(source.size) < 8:
                raise Refused("This picture has an unusual size.")
            source.seek(0)
            source.load()
            picture = ImageOps.exif_transpose(source)
            if picture.mode in ("RGBA", "LA", "P"):
                picture = picture.convert("RGBA")
                ground = Image.new("RGB", picture.size, "white")
                ground.paste(picture, mask=picture.getchannel("A"))
                picture = ground
            picture = picture.convert("RGB")
    except Refused:
        raise
    except Exception as exc:
        raise Refused("This is not a picture I can read safely.") from exc
    picture.thumbnail((IMAGE_SIDE, IMAGE_SIDE))
    out = io.BytesIO()
    picture.save(out, "PNG", compress_level=6)
    mime = "image/png"
    if out.tell() > 1_500_000:
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=88)
        mime = "image/jpeg"
    return {"mime": mime, "width": picture.width, "height": picture.height, "data": base64.b64encode(out.getvalue()).decode("ascii")}


def handle(req: dict[str, Any]) -> dict[str, Any]:
    if req["op"] == "image" and req.get("data"):
        return read_image(base64.b64decode(req["data"]))
    path = Path(req["path"])
    if path.stat().st_size > MAX_FILE:
        raise Refused("This file is too large.")
    if req["op"] == "image":
        return read_image(path.read_bytes())
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        pages = read_pdf(path)
    elif suffix == ".docx":
        pages = read_docx(path)
    elif suffix in TEXT_TYPES:
        pages = read_text(path)
    else:
        raise Refused("I can read PDF, DOCX and plain text files.")
    return {"pages": pages, "kind": suffix.lstrip(".")}


def main() -> int:
    netguard.install(loopback=False)
    req = json.loads(sys.stdin.buffer.readline())
    if sys.platform != "win32":
        import resource

        limit = int(req.get("memory_mb", 1500)) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    try:
        reply = {"ok": True, **handle(req)}
    except Refused as exc:
        reply = {"ok": False, "error": str(exc)}
    except MemoryError:
        reply = {"ok": False, "error": "This file needs too much memory to open safely."}
    except Exception as exc:
        reply = {"ok": False, "error": "This file is damaged or unusual, so I stopped reading it.", "detail": type(exc).__name__}
    sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode("utf-8", "replace"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
