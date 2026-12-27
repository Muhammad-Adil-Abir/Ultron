"""Turns the manuals (Markdown) into single-file web pages and PDFs. Needs the 'markdown' package, and Chrome for the PDFs."""

import base64
import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
MANUALS = ROOT / "docs" / "user-manual"
FONTS = ROOT / "src" / "ultron" / "assets" / "fonts"
LANGUAGES = {
    "english": ("en", "Contents", "manual", "troubleshooting guide"),
    "bangla": ("bn", "সূচিপত্র", "নির্দেশিকা", "সমস্যা সমাধান"),
}
STYLE = """
@page { size: A4; margin: 18mm 17mm 20mm; }
:root { --ink: #1c1a1b; --soft: #5d5658; --line: #ddd6d6; --crimson: #a50f25; --warn: #fff1d6; --note: #f3efef; }
* { box-sizing: border-box; }
body { margin: 0; color: var(--ink); background: #fff; font: 17px/1.6 'U Text', 'Nirmala UI', 'Segoe UI', sans-serif; }
main { max-width: 760px; margin: 0 auto; padding: 48px 24px 96px; }
h1, h2 { font-family: 'U Head', 'U Text', 'Nirmala UI', sans-serif; line-height: 1.2; text-wrap: balance; }
h1 { font-size: 44px; margin: 0 0 8px; }
h1 + p { color: var(--soft); margin-top: 0; }
h2 { font-size: 28px; margin: 56px 0 12px; }
:lang(bn) h1 { font-size: 38px; } :lang(bn) h2 { font-size: 25px; }
a { color: var(--crimson); }
nav { margin: 32px 0; padding: 20px 24px; background: var(--note); border-radius: 8px; }
nav strong { display: block; margin-bottom: 8px; }
nav a { display: block; padding: 4px 0; color: var(--ink); text-decoration: none; }
nav a:hover { color: var(--crimson); text-decoration: underline; }
table { width: 100%; border-collapse: collapse; margin: 20px 0; font-size: 16px; }
th, td { text-align: left; vertical-align: top; padding: 9px 16px 9px 0; border-bottom: 1px solid var(--line); }
th { color: var(--soft); font-weight: 600; }
pre { background: var(--note); padding: 10px 14px; border-radius: 6px; }
pre code { background: none; padding: 0; }
code { font: 0.92em 'Cascadia Mono', Consolas, monospace; background: var(--note); padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere; }
blockquote { margin: 18px 0; padding: 13px 18px; background: var(--note); border-radius: 8px; }
blockquote.warning { background: var(--warn); }
blockquote p { margin: 0; }
img { display: block; max-width: 100%; margin: 20px 0; border-radius: 8px; }
li { margin: 5px 0; }
:lang(bn) ol { list-style: bengali; }
p:has(+ ol) { break-after: avoid; }
@media print {
  body { font-size: 11pt; line-height: 1.5; }
  main { max-width: none; padding: 0; }
  h1 { font-size: 27pt; } h2 { font-size: 17pt; margin-top: 24pt; break-after: avoid; }
  table { font-size: 10.5pt; }
  img { max-height: 105mm; max-width: 100%; width: auto; }
  tr, blockquote, img, li { break-inside: avoid; }
  nav { break-after: page; }
}
"""


def font(name: str, file: str, weight: int) -> str:
    data = base64.b64encode((FONTS / file).read_bytes()).decode("ascii")
    span = "U+0964-0965,U+0980-09FF,U+200C-200D,U+25CC" if "Bengali" in file else "U+0000-024F,U+2000-206F,U+20A0-20CF,U+2190-21FF"
    return f"@font-face{{font-family:'{name}';font-weight:{weight};unicode-range:{span};src:url(data:font/ttf;base64,{data})}}"


def fonts() -> str:
    faces = [("U Text", "Barlow-Regular.ttf", 400), ("U Text", "Barlow-SemiBold.ttf", 700), ("U Head", "BarlowCondensed-SemiBold.ttf", 700)]
    faces += [(n, "NotoSansBengali-Regular.ttf", 400) for n in ("U Text",)] + [
        (n, "NotoSansBengali-SemiBold.ttf", 700) for n in ("U Text", "U Head")
    ]
    return "".join(font(*f) for f in faces)


def picture(folder: Path, match: re.Match[str]) -> str:
    file = (folder / match[1]).resolve()
    if not file.is_file():
        raise SystemExit(f"picture missing: {file.name}")
    return f'src="data:image/png;base64,{base64.b64encode(file.read_bytes()).decode("ascii")}"'


def page(source: Path, language: str) -> str:
    code, contents, *_ = LANGUAGES[language]
    text = source.read_text(encoding="utf-8")
    text = re.sub(r"\]\((\w+)\.md\)", r"](\1.html)", text)  # the text links to text, the web page to the web page
    text = re.sub(r"<!-- section: (\w+) -->\n## (.+)", r"## \2 {#\1}", text)
    text = re.sub(r"(^> .+\n)\n(?=> )", r"\1\n<!-- -->\n\n", text, flags=re.M)  # two warnings in a row stay two boxes
    body = markdown.markdown(text, extensions=["tables", "attr_list", "sane_lists", "fenced_code"])
    warning = "সতর্কতা:" if language == "bangla" else "Warning:"
    body = re.sub(rf"<blockquote>\s*<p><strong>{warning}", f'<blockquote class="warning"><p><strong>{warning}', body)
    links = "".join(f'<a href="#{m[1]}">{m[2]}</a>' for m in re.finditer(r'<h2 id="(\w+)">(.+?)</h2>', body))
    body = body.replace("<h2", f"<nav><strong>{contents}</strong>{links}</nav><h2", 1)
    body = re.sub(r'src="(\.\./images/[^"]+)"', lambda m: picture(source.parent, m), body)
    title = html.escape(re.sub(r"^# ", "", text.split("\n")[0]))
    return (
        f'<!DOCTYPE html>\n<html lang="{code}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"<title>{title}</title><style>{fonts()}{STYLE}</style></head><body><main>{body}</main></body></html>"
    )


def main() -> None:
    chrome = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--chrome=")), "")
    for language in LANGUAGES:
        for name in ("manual", "troubleshooting"):
            source = MANUALS / language / f"{name}.md"
            target = source.with_suffix(".html")
            target.write_text(page(source, language), encoding="utf-8")
            if chrome:
                with tempfile.TemporaryDirectory() as profile:
                    printed = Path(profile) / "page.html"  # links to other files cannot work inside a PDF
                    text = re.sub(r'<a href="(\w+)\.html">(.+?)</a>', r"\2 (\1.pdf)", target.read_text(encoding="utf-8"))
                    printed.write_text(text, encoding="utf-8")
                    subprocess.run(
                        [chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-background-networking", f"--user-data-dir={profile}", "--no-pdf-header-footer",
                         f"--print-to-pdf={source.with_suffix('.pdf')}", printed.as_uri()],
                        check=True, capture_output=True, timeout=120,
                    )  # fmt: skip


if __name__ == "__main__":
    main()
