import io
import time
import zipfile

import pytest

from ultron.core.errors import DocumentError, UltronError
from ultron.core.types import CancelToken, Mode, Privacy
from ultron.knowledge.library import split_passages
from ultron.knowledge.reader import read_document, read_image
from ultron.orchestration.assistant import Turn

BANGLA = "আমার সোনার বাংলা। এই চুক্তির মেয়াদ দুই বছর।"


def make_pdf(path, pages):
    """A small real PDF written by hand, so the test does not depend on a PDF library."""
    out, places = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    kids = " ".join(f"{4 + i * 2} 0 R" for i in range(len(pages)))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, text in enumerate(pages):
        lines = "".join(f"({line.replace('(', '').replace(')', '')}) Tj 0 -14 Td " for line in text.split("\n"))
        stream = f"BT /F1 11 Tf 50 780 Td {lines}ET".encode("latin-1", "replace")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + i * 2} 0 R >>".encode())
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    for number, body in enumerate(objects, 1):
        places.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    start = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010d} 00000 n \n".encode() for p in places))
    out.write(f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode())
    path.write_bytes(out.getvalue())
    return path


@pytest.mark.tid("T-31")
def test_ordinary_documents(tmp_path):
    import docx

    pdf = read_document(make_pdf(tmp_path / "a.pdf", ["Page one text", "Second page words"]))
    assert len(pdf.pages) == 2 and "Page one text" in pdf.pages[0] and "Second page words" in pdf.pages[1]
    word = docx.Document()
    word.add_paragraph("Intro line")
    table = word.add_table(1, 2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Price", "4500"
    word.add_paragraph(BANGLA)
    word.save(tmp_path / "b.docx")
    text = read_document(tmp_path / "b.docx").text
    assert "Intro line" in text and "Price | 4500" in text and BANGLA in text
    for encoding in ("utf-8", "utf-8-sig", "utf-16"):
        (tmp_path / "c.txt").write_text(BANGLA, encoding=encoding)
        assert read_document(tmp_path / "c.txt").text == BANGLA
    (tmp_path / "old.txt").write_bytes("caf\xe9".encode("cp1252"))
    assert read_document(tmp_path / "old.txt").text == "café"


def bomb(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * 400_000_000)
        z.writestr("[Content_Types].xml", b"<x/>")


def lol(path):
    text = '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa">' + "".join(f'<!ENTITY {c} "{"&" + p + ";" * 1}{("&" + p + ";") * 9}">' for p, c in zip("abcdefgh", "bcdefghi", strict=True)) + "]><w>&i;</w>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", text)
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')


@pytest.mark.tid("T-31")
@pytest.mark.parametrize("make", [
    lambda p: (p / "a.pdf").write_bytes(b"not a pdf at all"), lambda p: (p / "a.pdf").write_bytes(b"%PDF-1.7\n" + bytes(range(256)) * 50),
    lambda p: (p / "a.pdf").write_bytes(b""), lambda p: (p / "a.docx").write_bytes(b"PK\x03\x04broken"), lambda p: (p / "a.txt").write_bytes(b"MZ\x00\x01\x02" * 100),
    lambda p: bomb(p / "a.docx"), lambda p: lol(p / "a.docx"), lambda p: (p / "a.xyz").write_text("x"), lambda p: (p / "a.txt").write_text("   "),
    lambda p: (p / "a.txt").write_bytes(b"a" * 21_000_000),
], ids=["fake pdf", "damaged pdf", "empty pdf", "broken docx", "program as txt", "zip bomb", "xml bomb", "unknown type", "blank", "huge text"])
def test_damaged_and_hostile_documents_are_refused_safely(tmp_path, make):
    make(tmp_path)
    file = next(tmp_path.glob("a.*"))
    started = time.monotonic()
    with pytest.raises(DocumentError) as problem:
        read_document(file)
    assert "Sir" in problem.value.user_message and time.monotonic() - started < 30


@pytest.mark.tid("T-31")
def test_reader_can_be_stopped_and_has_no_network(tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    with pytest.raises(DocumentError, match="too long|took") as problem:
        read_document(tmp_path / "a.txt", seconds=0)
    assert "too long" in problem.value.user_message
    import subprocess
    import sys

    code = "from ultron.core import netguard; netguard.install(loopback=False)\nimport socket\ntry:\n  socket.create_connection(('127.0.0.1', 80))\nexcept PermissionError: print('blocked')"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "blocked"


@pytest.mark.tid("T-31", "T-35")
def test_pictures_are_cleaned(tmp_path):
    from PIL import Image

    exif = Image.Exif()
    exif[0x010E] = "MARKER secret location"
    Image.new("RGB", (4000, 1000), "red").save(tmp_path / "big.jpg", exif=exif)
    picture = read_image(tmp_path / "big.jpg")
    assert max(picture.width, picture.height) <= 1568 and b"MARKER" not in picture.data
    for bad in (b"", b"GIF89a broken", b"\x89PNG\r\n\x1a\n" + b"\x00" * 50):
        with pytest.raises(UltronError) as problem:
            read_image(bad)
        assert "Sir" in problem.value.user_message


def test_splitting_keeps_everything():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(20))
    pieces = split_passages(text)
    assert all(len(p) <= 900 for p in pieces)
    assert all(any(f"Paragraph {i}." in p for p in pieces) for i in range(20))


# Search quality: known questions against known documents ---------------------------------------------------

FACTS = [
    ("The rent is 1200 dollars per month and is due on the first day.", "How much is the monthly rent?"), ("Smoking is not allowed anywhere inside the building.", "Can I smoke in the building?"),
    ("The security deposit will be returned within thirty days after moving out.", "When do I get the deposit back?"), ("Pets are welcome, but dogs must stay under twenty kilograms.", "What is the rule for dogs?"),
    ("The heating system is serviced every October by Nordic Heat Company.", "Who services the heating?"), ("Parking space number 47 belongs to this apartment.", "Which parking space is mine?"),
    ("Guests may stay for at most fourteen nights without written permission.", "How long can guests stay?"), ("The emergency phone number for water leaks is 555 0147.", "What number do I call for a water leak?"),
    ("Internet service is provided by FiberLink at 500 megabits.", "Which company provides the internet?"), ("The tenant must replace smoke alarm batteries every year.", "Who replaces the smoke alarm batteries?"),
    ("Laundry machines in the basement cost two dollars per load.", "What does the laundry cost?"), ("The lease ends on 31 August 2027 and renews automatically.", "When does the lease end?"),
    ("Bicycles must be stored in the courtyard shed, not in the hallway.", "Where should I keep my bicycle?"), ("Painting the walls needs written approval from the owner.", "May I paint the walls?"),
    ("The key to the roof terrace is kept by the caretaker, Mrs Rahman.", "Who has the roof terrace key?"), ("Quiet hours run from ten in the evening to seven in the morning.", "When are the quiet hours?"),
    ("Rubbish is collected on Tuesday and recycling on Friday.", "What day is recycling collected?"), ("A late payment fee of 50 dollars applies after five days.", "What is the late fee?"),
    ("The insurance policy number is HN-88213 with Delta Mutual.", "What is the insurance policy number?"), ("The balcony may hold no more than 300 kilograms.", "How much weight can the balcony hold?"),
]


@pytest.fixture
def library(app, tmp_path):
    filler = "This section gives general background about the neighbourhood, the seasons and the history of the area. " * 4
    pages = [fact + "\n" + "\n".join(filler[i : i + 80] for i in range(0, len(filler), 80)) for fact, _ in FACTS]
    app.documents.add(make_pdf(tmp_path / "lease.pdf", pages))
    (tmp_path / "other.txt").write_text("A story about boats, rivers and a red lighthouse. " * 60)
    app.documents.add(tmp_path / "other.txt")
    return app.documents


@pytest.mark.tid("T-32")
def test_search_finds_the_right_page(library):
    hits, wrong = 0, []
    for page, (fact, question) in enumerate(FACTS, 1):
        found = library.search(question)
        good = any(p.page == page and fact[:30] in p.text.replace("\n", " ") for p in found)
        hits += good
        wrong += [] if good else [question]
        for p in found:
            if p.page:
                assert FACTS[p.page - 1][0][:20] in p.text.replace("\n", " ") or len(p.text) < 900, "the shown page must hold the passage"
    assert hits / len(FACTS) >= 0.85, wrong
    print(f"search: {hits} of {len(FACTS)}")


@pytest.mark.tid("T-32")
def test_bangla_search_and_place(app, tmp_path):
    (tmp_path / "bn.txt").write_text(BANGLA + "\n\n" + "অন্য কথা লেখা আছে এখানে। " * 80, encoding="utf-8")
    app.documents.add(tmp_path / "bn.txt")
    found = app.documents.search("চুক্তির মেয়াদ কত?")
    assert found and "দুই বছর" in found[0].text and found[0].place == "bn.txt"


@pytest.mark.tid("T-30", "T-32")
def test_same_file_once_and_removal_is_complete(library, app, tmp_path):
    count = len(library.documents())
    library.add(tmp_path / "other.txt")
    assert len(library.documents()) == count
    number = next(d["id"] for d in library.documents() if d["name"] == "other.txt")
    library.remove(number)
    assert not library.search("red lighthouse") or all(p.name != "other.txt" for p in library.search("red lighthouse"))
    assert app.db.query("SELECT count(*) n FROM chunks_fts WHERE chunks_fts MATCH 'lighthouse'")[0]["n"] == 0


@pytest.mark.tid("T-32")
def test_answer_carries_its_sources(cloud_app, provider, person, tmp_path):
    cloud_app.documents.add(make_pdf(tmp_path / "lease.pdf", [f for f, _ in FACTS]))
    provider.answer = "It is 1200 dollars [1]."
    reply = cloud_app.assistant.handle(Turn("How much is the monthly rent?", use_documents=True), person(consent=True), CancelToken())
    assert reply.sources[0].place == "lease.pdf, page 1" and reply.privacy is Privacy.PRIVATE
    assert 'ref="1" source="lease.pdf, page 1"' in provider.chats()[0]["body"]["messages"][-1]["content"]


# Memory and history ----------------------------------------------------------------------------------------


@pytest.mark.tid("T-30")
def test_nothing_is_remembered_without_approval(cloud_app, person):
    for text in ("Remember that I prefer dark mode", "My name is Karim and I live in Dhaka", "I like tea"):
        reply = cloud_app.assistant.handle(Turn(text), person(confirm=True, consent=True), CancelToken())
        assert not cloud_app.memories.all()
        assert reply.memory_request or reply.memory_suggestion or text == "I like tea"
    cloud_app.settings.update(lambda s: setattr(s.privacy, "suggest_memories", False))
    assert not cloud_app.assistant.handle(Turn("My name is Karim and I live in Dhaka"), person(consent=True), CancelToken()).memory_suggestion


@pytest.mark.tid("T-30", "T-25")
def test_memory_edit_delete_and_no_trace(app, home, person):
    number = app.memories.add("I prefer MARKERTEA")
    app.memories.edit(number, "I prefer coffee")
    text = app.assistant.handle(Turn("what do you remember about me"), person(), CancelToken()).text
    assert "coffee" in text and "MARKERTEA" not in text
    app.memories.delete(number)
    assert "do not remember" in app.assistant.handle(Turn("what do you remember about me"), person(), CancelToken()).text
    c = app.history.start("x")
    app.history.add(c, "user", "MARKERHISTORY words")
    assert app.history.search("MARKERHISTORY")
    app.history.delete_conversation(c)
    assert not app.history.search("MARKERHISTORY")
    from ultron.data.database import Database

    copy = home.temp / "plain-check.db"
    app.db.copy_to(copy)
    db = Database(copy, app.vault.key("database"))
    for table in ("messages", "memories", "messages_fts"):
        assert "MARKER" not in str(db.query(f"SELECT * FROM {table}"))
    db.close()


@pytest.mark.tid("T-30")
def test_history_rules(cloud_app, person):
    cloud_app.assistant.handle(Turn("What is tea?"), person(), CancelToken())
    talks = cloud_app.history.conversations()
    assert len(talks) == 1 and len(cloud_app.history.messages(talks[0]["id"])) == 2
    cloud_app.assistant.new_conversation()
    cloud_app.settings.update(lambda s: setattr(s.privacy, "save_history", False))
    cloud_app.assistant.handle(Turn("What is coffee?"), person(), CancelToken())
    assert len(cloud_app.history.conversations()) == 1
    cloud_app.db.execute("UPDATE conversations SET updated=1")
    assert cloud_app.history.purge(30) == 1 and not cloud_app.history.conversations()


@pytest.mark.tid("T-30")
def test_locking_forgets_everything_in_memory(app, person):
    app.memories.add("private thing")
    app.lock()
    assert app.db.in_memory and not app.memories.all() and not app.assistant.turns
    assert app.assistant.handle(Turn("what do you remember about me"), person(), CancelToken()).text.startswith("I do not remember")


@pytest.mark.tid("T-30")
def test_lock_after_quiet_time(app):
    app.last_activity -= app.settings.current.privacy.auto_lock_minutes * 60 + 1
    assert app.lock_if_idle() and not app.vault.unlocked


def test_no_engine_gives_a_helpful_answer(app, person):
    for mode in Mode:
        app.set_mode(mode)
        reply = app.assistant.handle(Turn("What is tea?"), person(), CancelToken())
        assert reply.error and "Sir" in reply.text and "Settings" in reply.text
