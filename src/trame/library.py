"""The user's books: those with a finished soundtrack, and adding new ones."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from trame.config import Config
from trame.epub import epub_to_text
from trame.gutenberg import extract_metadata, normalize_newlines, read_book_file
from trame.pipeline import PipelineError, RunContext, run_step
from trame.steps import s1_segment, s6_loop

@dataclass(frozen=True)
class BookInfo:
    book_id: str
    title: str
    author: str
    chapter_count: int  # 0 until segmented
    looped_count: int
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """A soundtrack exists: one loop per chapter."""
        return self.chapter_count > 0 and self.looped_count == self.chapter_count

    @property
    def label(self) -> str:
        return f"{self.title} — {self.author}" if self.author else self.title


def _book_ids(config: Config) -> list[str]:
    ids: set[str] = set()
    if config.paths.books_dir.is_dir():
        ids |= {p.stem for p in config.paths.books_dir.glob("*.txt")}
    if config.paths.runs_dir.is_dir():
        ids |= {p.parent.name for p in config.paths.runs_dir.glob(f"*/{s1_segment.INDEX_FILE}")}
    return sorted(i for i in ids if not i.startswith("_"))


def book_info(config: Config, book_id: str) -> BookInfo:
    ctx = RunContext(book_id=book_id, config=config)
    try:
        index = s1_segment.load_index(ctx)
    except PipelineError:
        book = config.book_path(book_id)
        meta = extract_metadata(read_book_file(book, errors="replace")) if book.is_file() else {}
        return BookInfo(book_id, meta.get("title", _title_from_id(book_id)), meta.get("author", ""), 0, 0)
    looped = sum(s6_loop.find_loop(ctx, c.number) is not None for c in index.chapters)
    return BookInfo(
        book_id, index.title or _title_from_id(book_id), index.author or "", len(index.chapters), looped, list(index.warnings)
    )


def _title_from_id(book_id: str) -> str:
    """Title of a book without Gutenberg header: its id, as words."""
    return book_id.replace("-", " ")


def _sort_key(book: BookInfo) -> str:
    title = book.title.casefold()
    return re.sub(r"^(the|a|an)\s+", "", title)


def generated_books(config: Config, query: str = "") -> list[BookInfo]:
    """Books with a finished soundtrack, in alphabetical order of title, filtered by `query`."""
    words = query.casefold().split()
    books = [b for b in (book_info(config, i) for i in _book_ids(config)) if b.complete]
    books = [b for b in books if all(w in f"{b.title} {b.author}".casefold() for w in words)]
    return sorted(books, key=_sort_key)


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60].rstrip("-") or "book"


def _same_text(a: str, b: str) -> bool:
    """Equal but for whitespace. A downloaded text has CRLF line ends, which come back
    from disk changed (doubled on Windows), so a plain comparison never matched."""
    return a.split() == b.split()


def add_book(config: Config, text: str, fallback_title: str) -> tuple[BookInfo, bool]:
    """Save a book under data/books/ and segment it (free, unless the code is unsure of
    the chapters: the segmentation arbiter then costs under 0.01 USD).

    Returns (info, added); added is False if the same text was already there.
    """
    meta = extract_metadata(text)
    title = meta.get("title") or fallback_title
    base = slugify(title)
    book_id, n = base, 1
    while (path := config.book_path(book_id)).is_file():
        if _same_text(read_book_file(path, errors="replace"), text):
            return book_info(config, book_id), False
        n += 1
        book_id = f"{base}-{n}"
    path.parent.mkdir(parents=True, exist_ok=True)
    # One "\n" per line break on every system: written as is, a "\r\n" text gets its breaks
    # doubled on Windows, which misleads the heading detection.
    path.write_text(normalize_newlines(text), encoding="utf-8", newline="\n")
    try:
        run_step(s1_segment.STEP, RunContext(book_id=book_id, config=config))
    except PipelineError:
        path.unlink()
        raise
    return book_info(config, book_id), True


def read_upload(path: Path) -> str:
    """Text of an uploaded book: a .txt file, or an .epub laid out like a Gutenberg TXT."""
    data = path.read_bytes()
    if path.suffix.lower() == ".epub":
        return epub_to_text(data)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")
