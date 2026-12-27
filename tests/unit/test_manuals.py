"""The English and Bangla manuals must cover the same things and carry the same warnings."""

import re
from pathlib import Path

import pytest

MANUALS = Path(__file__).resolve().parents[2] / "docs" / "user-manual"
WORDS = {"english": ("Warning:", "Note:"), "bangla": ("সতর্কতা:", "মনে রাখুন:")}


def sections(language, name):
    text = (MANUALS / language / f"{name}.md").read_text(encoding="utf-8")
    parts = re.split(r"<!-- section: (\w+) -->\n", text)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def shape(language, body):
    warning, note = WORDS[language]
    rows = [line for line in body.splitlines() if line.startswith("|")]
    return {
        "warnings": body.count(f"> **{warning}**"), "notes": body.count(f"> **{note}**"), "table rows": len(rows), "columns": [r.count("|") for r in rows],
        "pictures": re.findall(r"\((\.\./images/[\w-]+\.png)\)", body), "bullets": len(re.findall(r"^- ", body, re.M)), "steps": len(re.findall(r"^[0-9০-৯]+[.।] ", body, re.M)),
        "names": sorted(re.findall(r"`([^`]+)`", body)),
    }


@pytest.mark.tid("T-47")
@pytest.mark.parametrize("name", ["manual", "troubleshooting"])
def test_same_coverage(name):
    english, bangla = sections("english", name), sections("bangla", name)
    assert list(english) == list(bangla) and len(english) >= 10
    for key in english:
        assert shape("english", english[key]) == shape("bangla", bangla[key]), key


@pytest.mark.tid("T-47")
def test_pictures_are_real_and_every_one_is_used():
    used = set(re.findall(r"images/([\w-]+\.png)", (MANUALS / "english" / "manual.md").read_text(encoding="utf-8")))
    there = {p.name for p in (MANUALS / "images").glob("*.png")}
    assert used == there


@pytest.mark.tid("T-47")
def test_no_false_promises():
    for language in WORDS:
        for file in (MANUALS / language).glob("*.md"):
            text = file.read_text(encoding="utf-8")
            for claim in ("zero trace", "zero-trace", "100% secure", "completely secure", "unhackable", "military", "leaves no trace", "guarantee"):
                assert claim not in text.lower(), (file.name, claim)
    assert "cannot promise to leave no traces" in (MANUALS / "english" / "manual.md").read_text(encoding="utf-8")
    assert "একেবারে চিহ্ন না রাখার প্রতিশ্রুতি দিতে পারে না" in (MANUALS / "bangla" / "manual.md").read_text(encoding="utf-8")


@pytest.mark.tid("T-47")
def test_buttons_named_in_the_manual_exist():
    """Each name in bold that is a button or tab must be found in the interface code."""
    source = "".join(p.read_text(encoding="utf-8") for p in (MANUALS.parents[1] / "src" / "ultron" / "interface").glob("*.py"))
    names = set()
    for file in (MANUALS / "bangla").glob("*.md"):  # in the Bangla manual, English words in bold are always interface names
        names |= set(re.findall(r"\*\*([A-Z][A-Za-z0-9 ,.'-]+)\*\*", file.read_text(encoding="utf-8")))
    windows = {"Qwen3.5 4B", "More info", "Run anyway", "Eject", "Local AI", "Cloud AI", "Automatic", "Private", "Link", "Program check", "Speed test", "Record of actions", "Vault", "Pilot", "Vision", "Neural Interface", "Crimson Reactor"}
    missing = sorted(n for n in names - windows if n not in source and n.lower() not in source.lower())
    assert not missing, missing
