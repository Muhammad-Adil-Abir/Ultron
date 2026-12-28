"""The document library: splits text into passages, indexes them and finds the best ones with their page."""

import math
import re
import time
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ultron.core.errors import DocumentError, UltronError
from ultron.core.files import sha256_file
from ultron.core.types import CancelToken
from ultron.data.database import Database
from ultron.data.stores import match_query
from ultron.knowledge.reader import DocumentText, read_document

SIZE, OVERLAP = 900, 150
STOP = {
    "the",
    "a",
    "an",
    "of",
    "to",
    "in",
    "is",
    "are",
    "was",
    "were",
    "and",
    "or",
    "for",
    "on",
    "with",
    "at",
    "by",
    "from",
    "as",
    "it",
    "this",
    "that",
    "these",
    "those",
    "what",
    "which",
    "who",
    "whom",
    "whose",
    "how",
    "why",
    "when",
    "where",
    "do",
    "does",
    "did",
    "can",
    "could",
    "would",
    "should",
    "my",
    "your",
    "me",
    "i",
    "you",
    "we",
    "he",
    "she",
    "they",
    "be",
    "been",
    "has",
    "have",
    "had",
    "not",
    "no",
    "about",
    "please",
    "tell",
    "give",
    "show",
    "find",
    "sir",
}


@dataclass(frozen=True)
class Passage:
    chunk: int
    document: int
    name: str
    page: int
    text: str
    score: float

    @property
    def place(self) -> str:
        return f"{self.name}, page {self.page}" if self.page else self.name


class Embedder(Protocol):
    @property
    def model_id(self) -> str: ...

    def embed(self, texts: list[str], cancel: CancelToken) -> list[list[float]]: ...


def split_passages(text: str) -> list[str]:
    """Pieces of about 900 characters that end at a paragraph or sentence where possible."""
    text = re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()
    out, start = [], 0
    while start < len(text):
        end = min(start + SIZE, len(text))
        if end < len(text):
            window = text[start + SIZE // 2 : end]
            cut = max(window.rfind("\n\n"), window.rfind("\n"))
            if cut < 0:
                cut = max(window.rfind(m) + 1 for m in (". ", "? ", "! ", "। "))
            if cut <= 0:
                cut = window.rfind(" ")
            if cut > 0:
                end = start + SIZE // 2 + cut
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(text):
            break
        next_start = max(end - OVERLAP, start + 1)
        space = text.find(" ", next_start, end)
        start = space + 1 if space > 0 else next_start
    return out


def _normal(vector: list[float]) -> list[float]:
    size = math.sqrt(math.sumprod(vector, vector)) or 1.0
    return [v / size for v in vector]


class DocumentLibrary:
    def __init__(
        self, db: Database, embedder: Embedder | None = None, reader: Callable[[Path, CancelToken], DocumentText] = read_document
    ) -> None:
        self.db = db
        self.embedder = embedder
        self._read = reader

    def add(self, path: Path, cancel: CancelToken | None = None, progress: Callable[[str], None] = lambda _: None) -> int:
        cancel = cancel or CancelToken()
        path = path.resolve()
        if not path.is_file():
            raise DocumentError("I could not find that file, Sir.")
        digest = sha256_file(path)
        if row := self.db.one("SELECT id FROM documents WHERE sha256=?", (digest,)):
            return int(row["id"])
        progress(f"Reading {path.name}")
        content = self._read(path, cancel)
        paged = content.kind == "pdf"
        pieces = [(number if paged else 0, piece) for number, page in enumerate(content.pages, 1) for piece in split_passages(page)]
        progress(f"Indexing {len(pieces)} passages")
        with self.db.transaction():
            document = self.db.execute(
                "INSERT INTO documents(path, name, sha256, kind, pages, added) VALUES(?,?,?,?,?,?)",
                (str(path), path.name, digest, content.kind, len(content.pages) if paged else 0, time.time()),
            )
            chunks = []
            for ordinal, (page, piece) in enumerate(pieces):
                cancel.check()
                chunks.append(
                    self.db.execute(
                        "INSERT INTO chunks(document, page, ordinal, content) VALUES(?,?,?,?)", (document, page, ordinal, piece)
                    )
                )
        if self.embedder and self.embedder.model_id:
            progress("Indexing by meaning")
            try:
                self._embed(chunks, [p for _, p in pieces], cancel)
            except UltronError:
                progress("Word search is ready. Search by meaning could not be prepared.")
        return document

    def _embed(self, chunks: list[int], texts: list[str], cancel: CancelToken) -> None:
        if self.embedder is None:
            return
        model = self.embedder.model_id
        vectors = self.embedder.embed(texts, cancel)
        with self.db.transaction():
            for chunk, vector in zip(chunks, vectors, strict=False):
                self.db.execute(
                    "INSERT OR REPLACE INTO embeddings(chunk, model, vector) VALUES(?,?,?)",
                    (chunk, model, array("f", _normal(vector)).tobytes()),
                )

    def documents(self) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT d.*, count(c.id) AS passages FROM documents d LEFT JOIN chunks c ON c.document=d.id GROUP BY d.id ORDER BY d.added DESC"
        )

    def remove(self, document: int) -> None:
        self.db.execute("DELETE FROM documents WHERE id=?", (document,))

    def remove_all(self) -> None:
        self.db.execute("DELETE FROM documents")

    def _passages(self, ids: list[int], scores: dict[int, float]) -> list[Passage]:
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        rows = self.db.query(
            f"SELECT c.id, c.document, c.page, c.content, d.name FROM chunks c JOIN documents d ON d.id=c.document WHERE c.id IN ({marks})",
            ids,
        )
        found = [Passage(r["id"], r["document"], r["name"], r["page"], r["content"], scores[r["id"]]) for r in rows]
        return sorted(found, key=lambda p: -p.score)

    def search(
        self, question: str, *, documents: list[int] | None = None, limit: int = 5, cancel: CancelToken | None = None
    ) -> list[Passage]:
        words = " ".join(w for w in re.findall(r"[\w\u0980-\u09FF]+", question.lower()) if w not in STOP)
        query = match_query(words or question)
        ranks: list[list[int]] = []
        where, extra = "", []
        if documents:
            where = f" AND c.document IN ({','.join('?' * len(documents))})"
            extra = list(documents)
        if query:
            rows = self.db.query(
                f"SELECT f.rowid AS id FROM chunks_fts f JOIN chunks c ON c.id=f.rowid WHERE chunks_fts MATCH ?{where} ORDER BY rank LIMIT 40",
                [query, *extra],
            )
            ranks.append([r["id"] for r in rows])
        if self.embedder and self.embedder.model_id:
            ranks.append(self._by_meaning(question, where, extra, cancel or CancelToken()))
        scores: dict[int, float] = {}
        for order in ranks:  # reciprocal rank fusion: a passage high in both lists wins
            for place, chunk in enumerate(order):
                scores[chunk] = scores.get(chunk, 0.0) + 1.0 / (60 + place)
        best = sorted(scores, key=lambda c: -scores[c])[:limit]
        return self._passages(best, scores)

    def _by_meaning(self, question: str, where: str, extra: list[int], cancel: CancelToken) -> list[int]:
        if self.embedder is None:
            return []
        try:
            wanted = _normal(self.embedder.embed([question], cancel)[0])
        except UltronError, IndexError:
            return []
        rows = self.db.query(
            f"SELECT e.chunk, e.vector FROM embeddings e JOIN chunks c ON c.id=e.chunk WHERE e.model=?{where}",
            [self.embedder.model_id, *extra],
        )
        scored = []
        for row in rows:
            vector = array("f")
            vector.frombytes(row["vector"])
            if len(vector) == len(wanted):
                scored.append((math.sumprod(vector, wanted), row["chunk"]))
        return [chunk for _, chunk in sorted(scored, reverse=True)[:40]]

    def first_passages(self, documents: list[int], limit: int = 6) -> list[Passage]:
        """Used for requests such as 'summarise this', which match no particular words."""
        ids = [
            r["id"] for d in documents for r in self.db.query("SELECT id FROM chunks WHERE document=? ORDER BY ordinal LIMIT ?", (d, limit))
        ]
        return self._passages(ids[:limit], {c: 1.0 - i / 1000 for i, c in enumerate(ids[:limit])})


def as_context(passages: list[Passage]) -> str:
    """Passages for the AI, clearly fenced as information. Fence marks inside the text are neutralised."""
    blocks = []
    for number, p in enumerate(passages, 1):
        body = re.sub(r"</?\s*(document|memory|image)\b", lambda m: m.group(0).replace("<", "‹"), p.text, flags=re.I)
        name = re.sub(r"[\"<>\n]", "'", p.place)
        blocks.append(f'<document ref="{number}" source="{name}">\n{body}\n</document>')
    return "\n".join(blocks)
