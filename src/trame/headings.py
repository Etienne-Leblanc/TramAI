"""Chapter heading recognition for plain-text novels.

Inspired by existing work:
- JonathanReeve/chapterize: strict Roman numeral grammar, number words and
  ordinals ("Chapter the First"), "II. THE TITLE" headings, bare numerals.
  Its pitfalls are avoided: a word boundary after the number (it accepts
  "Chapter Mary"), and no fixed 4-line gap for tables of contents (it also
  removes real short chapters).
- Chapter Captor (Pethe, Kim and Skiena, EMNLP 2020): a heading is a
  combination of a keyword, a number (Roman, digits, cardinal or ordinal
  words), punctuation and an optional title. Keep the headings that follow
  the book's dominant format, and check that numbers form increasing
  sequences, restarting at Book/Part boundaries.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

_UNITS = [
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
    "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_UNIT_ORDINALS = [
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth",
    "eighteenth", "nineteenth",
]
_TEN_ORDINALS = ["twentieth", "thirtieth", "fortieth", "fiftieth", "sixtieth", "seventieth", "eightieth", "ninetieth"]

_CARDINALS: dict[str, int] = {w: i + 1 for i, w in enumerate(_UNITS)}
_ORDINALS: dict[str, int] = {w: i + 1 for i, w in enumerate(_UNIT_ORDINALS)}
for t, word in enumerate(_TENS):
    _CARDINALS[word] = 20 + 10 * t
    _ORDINALS[_TEN_ORDINALS[t]] = 20 + 10 * t
    for u in range(9):
        _CARDINALS[f"{word}-{_UNITS[u]}"] = 21 + 10 * t + u
        _ORDINALS[f"{word}-{_UNIT_ORDINALS[u]}"] = 21 + 10 * t + u


def _alternation(words: list[str]) -> str:
    # Longest first, and "-" may also be written as a space.
    return "|".join(w.replace("-", "[- ]") for w in sorted(words, key=len, reverse=True))


# The final lookbehind forbids an empty match (the chapterize bug behind "Chapter Mary").
ROMAN = r"(?=[MDCLXVI])M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})(?<=[MDCLXVImdclxvi])"
_NUMBER = (
    rf"(?P<num>\d{{1,3}}|{ROMAN}|{_alternation(list(_CARDINALS))}"
    rf"|(?:the\s+)?(?:{_alternation(list(_ORDINALS))}|last))"
)
_TAIL = r"\b\s*[.:\-–—]*\s*(?P<title>.*?)\s*$"

# "Chap." and letter-spaced keywords ("C H A P. XII", Tristram Shandy) are chapters too.
_CHAPTER_WORD = r"chapter|stave|letter|chap\.?|c\s+h\s+a\s+p(?:\s+t\s+e\s+r)?\s*\.?"
_CHAPTER_KEYWORD = re.compile(rf"^\s*(?P<kw>{_CHAPTER_WORD})\s+{_NUMBER}{_TAIL}", re.IGNORECASE)
# After a keyword, a malformed Roman numeral in capitals is still a number ("C H A P. XVLIII").
_CHAPTER_LOOSE_ROMAN = re.compile(rf"^\s*(?P<kw>(?i:{_CHAPTER_WORD}))\s+(?P<num>[MDCLXVI]+){_TAIL}")
_PART_KEYWORD = re.compile(rf"^\s*(?P<kw>book|part|volume)\s+{_NUMBER}{_TAIL}", re.IGNORECASE)
# Case-sensitive forms without a keyword.
_ROMAN_TITLE = re.compile(rf"^\s*(?P<num>{ROMAN})\.\s+(?P<title>[A-Z][A-Za-z'’].*?)\s*$")
_ROMAN_ALONE = re.compile(rf"^\s*(?P<num>{ROMAN})\.?\s*$")
_ARABIC_ALONE = re.compile(r"^\s*(?P<num>\d{1,3})\.?\s*$")

_MAX_HEADING_LEN = 100
_MAX_TITLE_LINE_LEN = 70
_KEYWORD_STYLES = {"chapter", "stave", "letter"}
# A mixed-case title line must not end like a sentence ("Down the Rabbit-Hole", "Who Stole the Tarts?").
_SENTENCE_END = re.compile(r"[.,;:]\s*$")

Kind = Literal["chapter", "part"]


@dataclass(frozen=True)
class Heading:
    line: int  # index of the heading line
    end_line: int  # index of the last line of the heading (title on the next line)
    text: str  # heading as written, title line included
    kind: Kind
    style: str  # format family: "chapter", "stave", "letter", "book", "roman-title", "roman", "arabic"...
    number: int | None
    title: str


def number_value(token: str) -> int | None:
    token = re.sub(r"\s+", " ", token.strip().lower())
    token = token.removeprefix("the ").replace(" ", "-")
    if token.isdigit():
        return int(token)
    if token in _CARDINALS:
        return _CARDINALS[token]
    if token in _ORDINALS:
        return _ORDINALS[token]
    if token == "last":
        return None
    return roman_value(token)


def roman_value(token: str) -> int | None:
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    if not token or any(c not in values for c in token.lower()):
        return None
    total = 0
    digits = [values[c] for c in token.lower()]
    for i, v in enumerate(digits):
        total += -v if i + 1 < len(digits) and digits[i + 1] > v else v
    return total


def _blank(lines: list[str], i: int) -> bool:
    return i < 0 or i >= len(lines) or not lines[i].strip()


def _title_line(lines: list[str], i: int, mixed_case: bool = False) -> bool:
    """A short line used as the title under a heading such as 'CHAPTER I.'

    It is in capitals; with `mixed_case` (right under a "Chapter N" heading), it may also be
    a mixed-case title ("Down the Rabbit-Hole") that starts with a capital and does not end
    like a sentence.
    """
    line = lines[i].strip() if 0 <= i < len(lines) else ""
    if not line or len(line) > _MAX_TITLE_LINE_LEN or not _blank(lines, i + 1):
        return False
    if _match(line) is not None:  # "BOOK I" followed by "CHAPTER I": two headings, not a title
        return False
    if line.isupper():
        return True
    first_letter = next((c for c in line if c.isalpha()), "")
    return mixed_case and first_letter.isupper() and not _SENTENCE_END.search(line)


def _keyword_style(keyword: str) -> str:
    """'Chapter', 'CHAP.' and 'C H A P.' are one style: 'chapter'."""
    word = re.sub(r"[\s.]", "", keyword).lower()
    return "chapter" if word in ("chap", "chapter") else word


def _match(line: str) -> tuple[Kind, str, re.Match[str]] | None:
    if len(line.strip()) > _MAX_HEADING_LEN:
        return None
    if m := _CHAPTER_KEYWORD.match(line) or _CHAPTER_LOOSE_ROMAN.match(line):
        return "chapter", _keyword_style(m.group("kw")), m
    if m := _PART_KEYWORD.match(line):
        return "part", m.group("kw").lower(), m
    if m := _ROMAN_TITLE.match(line):
        return "chapter", "roman-title", m
    if m := _ROMAN_ALONE.match(line):
        return "chapter", "roman", m
    if m := _ARABIC_ALONE.match(line):
        return "chapter", "arabic", m
    return None


def parse_heading(line: str) -> Heading | None:
    """The line read as a heading on its own (line numbers 0), or None if it has not the form of one."""
    matched = _match(line)
    if matched is None:
        return None
    kind, style, m = matched
    title = (m.groupdict().get("title") or "").strip()
    return Heading(0, 0, line.strip(), kind, style, number_value(m.group("num")), title)


def find_candidates(lines: list[str]) -> list[Heading]:
    """Every line that looks like a heading and stands on its own (blank line before and after)."""
    found: list[Heading] = []
    for i, line in enumerate(lines):
        if not _blank(lines, i - 1) or (found and i <= found[-1].end_line):
            continue
        matched = _match(line)
        if matched is None:
            continue
        kind, style, m = matched
        title = m.groupdict().get("title") or ""
        end = i
        if not _blank(lines, i + 1):
            # Only a short all-caps title may sit right under a heading with no title.
            if title or not _title_line(lines, i + 1, mixed_case=style in _KEYWORD_STYLES):
                continue
            end, title = i + 1, lines[i + 1].strip()
        elif not title and _title_line(lines, i + 2):
            end, title = i + 2, lines[i + 2].strip()
        text = " ".join(lines[j].strip() for j in range(i, end + 1) if lines[j].strip())
        found.append(Heading(i, end, text, kind, style, number_value(m.group("num")), title.strip()))
    return found


def select_headings(candidates: list[Heading]) -> list[Heading]:
    """Keep the headings that follow the book's own format.

    If the book uses keyword headings ("Chapter", "Stave", "Letter"), bare
    numerals are ignored: they are then section numbers, lists or verses.
    Otherwise the most frequent keyword-less format wins. Part headings
    ("Book", "Part", "Volume") are kept as boundaries; when the book has no
    chapter headings at all, they become the chapters.
    """
    chapters = [h for h in candidates if h.kind == "chapter"]
    parts = [h for h in candidates if h.kind == "part"]
    if not chapters:
        return [Heading(h.line, h.end_line, h.text, "chapter", h.style, h.number, h.title) for h in parts]
    keyword = [h for h in chapters if h.style in _KEYWORD_STYLES]
    if keyword:
        kept = keyword
    else:
        counts: dict[str, int] = {}
        for h in chapters:
            counts[h.style] = counts.get(h.style, 0) + 1
        best = max(counts, key=lambda s: counts[s])
        kept = [h for h in chapters if h.style == best]
    return sorted(kept + parts, key=lambda h: h.line)


def sequence_warnings(headings: list[Heading]) -> list[str]:
    """Report gaps in chapter numbering.

    Numbers may restart at 1 after a part heading or a change of style
    (e.g. "Letter 1-4" then "Chapter 1"); after a part heading they may also
    go on from the previous part (Little Women: Part 2 starts at chapter 24).
    """
    warnings: list[str] = []
    previous: Heading | None = None
    for h in headings:
        if h.kind == "chapter" and h.number is not None:
            same_run = previous is not None and previous.style == h.style and previous.number is not None
            expected = previous.number + 1 if same_run else 1
            if h.number not in (expected, 1):
                warnings.append(f"Chapter number {h.number} where {expected} was expected: {h.text!r}")
            previous = h
    return warnings
