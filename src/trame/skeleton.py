"""Book skeleton: the lines that may be headings, and the table of contents.

Free and deterministic. Step 1 aligns the table of contents with the skeleton
when the numbered headings are doubtful (collections whose titles have no
number, numbered sections inside stories). The skeleton is also meant to be
what an LLM arbiter reads in place of the whole book (task S4).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from trame.headings import Heading, parse_heading

_MAX_LINE_LEN = 70
# A heading may run over a few lines ("THE PARABLES." / "XXXVII-LXXI.").
_MAX_BLOCK_LINES = 3
_PREVIEW_WORDS = 12
# The table of contents is near the start of the book.
_CONTENTS_SEARCH_LINES = 600
_CONTENTS_TITLE = re.compile(r"^\s*(?:table\s+of\s+)?contents\.?\s*$", re.IGNORECASE)
_MAX_ENTRY_LEN = 100
# "TITLE      35", "_Title_     3", "PART ONE   _Page 3_", "Title ....... 12", "Preface   vii"
# Roman page numbers are in lower case: "CHAPTER   XII" keeps its number.
_PAGE_REF = re.compile(r"(?:\s{2,}|\s*\.{2,}\s*|\s*…\s*)(?:_?page\s*)?(?:\d+|(?-i:[ivxlc]+))_?\s*$", re.IGNORECASE)
_PAGE_HEADER = re.compile(r"^\s*page\s*$", re.IGNORECASE)
# Entries that are not units of the story.
_MATTER = re.compile(
    r"^(preface|introduction|introductory note|foreword|prefatory note|note|notes|contents|illustrations"
    r"|list of illustrations|appendix|index|glossary|footnotes|endnotes|bibliography|transcriber s notes?"
    r"|the end|dedication|errata)$"
)
# Another list after the table of contents ends it.
_NEXT_LIST = re.compile(r"^(list of )?(illustrations|plates|maps)$")
# "I.", "XII", "12.", "Chapter 3": the numbering in front of a title.
_LEADING_NUMBER = re.compile(r"^(?:(?:chapter|chap|stave|letter|book|part)\s+)?(?:[ivxlcdm]+|\d+)\s+")


@dataclass(frozen=True)
class SkeletonLine:
    """A line that may be a heading, with what follows it."""

    line: int
    end_line: int
    text: str
    heading: Heading | None  # the numbered heading this line is, if any
    words_after: int  # words up to the next skeleton line
    preview: str  # first words after it


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _key(text: str) -> str:
    """Comparison form: lower case words, punctuation and markup dropped."""
    return " ".join(_words(text))


def _blank(lines: list[str], i: int) -> bool:
    return i < 0 or i >= len(lines) or not lines[i].strip()


def _title_like(line: str) -> bool:
    """A short line in capitals, or in title case ("Down the Rabbit-Hole").

    It starts with a letter or a digit: a line in quotes is dialogue ('"Why not?"').
    """
    line = line.strip("_ ")
    if not line or len(line) > _MAX_LINE_LEN or not line[0].isalnum():
        return False
    if line.isupper():
        return True
    words = re.findall(r"[^\W\d_][\w'’-]*", line)
    return bool(words) and all(w[0].isupper() for w in words if len(w) >= 4) and words[0][0].isupper()


def _title_block(lines: list[str], i: int) -> int | None:
    """Last line of an isolated block of one to three title-like lines starting at i."""
    if not _blank(lines, i - 1):
        return None
    end = i
    while not _blank(lines, end + 1):
        end += 1
        if end - i + 1 > _MAX_BLOCK_LINES:
            return None
    return end if all(_title_like(lines[j].strip()) for j in range(i, end + 1)) else None


def find_skeleton(lines: list[str], headings: list[Heading]) -> list[SkeletonLine]:
    """Numbered headings, plus every isolated short block (one to three lines) in capitals or title case.

    `headings` are the candidates found by trame.headings; a heading and the title
    line under it are one skeleton line.
    """
    by_line = {h.line: h for h in headings}
    found: list[tuple[int, int, str, Heading | None]] = []
    i = 0
    while i < len(lines):
        if (h := by_line.get(i)) is not None:
            found.append((h.line, h.end_line, h.text, h))
            i = h.end_line + 1
            continue
        if (end := _title_block(lines, i)) is not None:
            found.append((i, end, " ".join(lines[j].strip() for j in range(i, end + 1)), None))
            i = end + 1
            continue
        i += 1
    skeleton: list[SkeletonLine] = []
    for k, (start, end, text, heading) in enumerate(found):
        stop = found[k + 1][0] if k + 1 < len(found) else len(lines)
        after = " ".join(lines[end + 1 : stop]).split()
        skeleton.append(SkeletonLine(start, end, text, heading, len(after), " ".join(after[:_PREVIEW_WORDS])))
    return skeleton


@dataclass(frozen=True)
class Contents:
    """The table of contents: its entries, in order, and where it ends."""

    entries: list[str]
    end_line: int


def find_contents(lines: list[str]) -> Contents | None:
    """The entries listed under a "CONTENTS" line near the start of the book.

    The table ends at a wider gap than the one between its first entries, at a line
    that is neither a heading nor a title, or at another list ("ILLUSTRATIONS").
    Page numbers and italics markup are dropped; a bare "CHAPTER I" and the title on
    the next line are one entry. Entries that are not units of the story are left
    out: parts ("BOOK I", "PART TWO"), preface, notes, appendix...
    """
    start = next((i for i, line in enumerate(lines[:_CONTENTS_SEARCH_LINES]) if _CONTENTS_TITLE.match(line)), None)
    if start is None:
        return None
    entries: list[str] = []
    gap: int | None = None  # blank lines between the first two entries
    blanks, i = 0, start + 1
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            blanks += 1
            if entries and blanks >= (gap or 0) + 2:
                break
            i += 1
            continue
        entry = _PAGE_REF.sub("", line.replace("_", "")).strip()
        if entries and gap is None:
            gap = blanks
        blanks = 0
        if entry and not _PAGE_HEADER.match(entry):
            if len(line) > _MAX_ENTRY_LEN or _NEXT_LIST.match(_key(entry)):
                break
            if parse_heading(entry) is None and not _title_like(entry):
                break
            entries.append(entry)
        i += 1
    kept = [e for e in _join_titles(entries) if _is_unit(e)]
    return Contents(kept, i) if len(kept) >= 2 else None


def _join_titles(entries: list[str]) -> list[str]:
    """ "CHAPTER I" followed by "The One Thing Needful": one entry.

    Only when every bare chapter entry has a title under it; in a collection, "CHAPTER VIII"
    may be followed by the title of the next story.
    """
    parsed = [parse_heading(e) for e in entries]
    bare = [k for k, h in enumerate(parsed) if h is not None and h.kind == "chapter" and not h.title]
    if not bare or any(k + 1 >= len(entries) or parsed[k + 1] is not None for k in bare):
        return entries
    joined: list[str] = []
    for k, entry in enumerate(entries):
        if k - 1 in bare:
            joined[-1] = f"{joined[-1]} {entry}"
        else:
            joined.append(entry)
    return joined


def _is_unit(entry: str) -> bool:
    heading = parse_heading(entry)
    return (heading is None or heading.kind != "part") and not _MATTER.match(_key(entry))


# Words the text may add around the entry's title ("THE AVU OBSERVATORY" / "IN THE AVU OBSERVATORY").
_MAX_EXTRA_WORDS = 2


def _covers(entry_key: str, line_key: str) -> bool:
    """Same words, or the entry followed by a subtitle, or the entry with a few words around it."""
    if entry_key == line_key or line_key.startswith(entry_key + " "):
        return True
    extra = len(line_key.split()) - len(entry_key.split())
    return 0 < extra <= _MAX_EXTRA_WORDS and f" {entry_key} " in f" {line_key} "


def _same_title(entry: str, line: str) -> bool:
    """The entry names this line.

    The numbering may be on one side only: "I. THE CONE" in the table, "THE CONE." in the text.
    """
    e, t = _key(entry), _key(line)
    if not e or not t:
        return False
    if _covers(e, t):
        return True
    e_bare, t_bare = _LEADING_NUMBER.sub("", e), _LEADING_NUMBER.sub("", t)
    return (e_bare != e or t_bare != t) and bool(e_bare) and bool(t_bare) and _covers(e_bare, t_bare)


def align_contents(contents: Contents, skeleton: list[SkeletonLine]) -> list[SkeletonLine] | None:
    """The skeleton lines that start each entry of the table, in order.

    None unless every entry is found after the table, in the same order.
    """
    matched: list[SkeletonLine] = []
    rest = [s for s in skeleton if s.line > contents.end_line]
    pos = 0
    for entry in contents.entries:
        k = next((j for j in range(pos, len(rest)) if _same_title(entry, rest[j].text)), None)
        if k is None:
            return None
        matched.append(rest[k])
        pos = k + 1
    return matched
