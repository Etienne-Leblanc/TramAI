"""Project Gutenberg boilerplate removal and light text cleanup.

Inspired by existing tools, keeping what is robust and avoiding their known pitfalls:
- c-w/gutenberg `strip_headers` (also used by the Standardized Project Gutenberg
  Corpus): wide list of start/end markers, including pre-2000 "SMALL PRINT"
  headers, and skipping of the "<<THIS ELECTRONIC VERSION OF ... >>" legalese.
  Unlike it, a generic marker such as "Produced by" never discards text found
  after the real body has started.
- ropensci/gutenbergr `gutenberg_strip`: drop the credits paragraphs ("Produced
  by", "Transcribed from"...) right after the start marker.
- kiasar/gutenberg_cleaner: remove [Illustration] blocks. Its aggressive rules
  (short paragraphs, all-caps lines) are not used: they also delete dialogue and
  chapter headings.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

# Real body start/end markers. Checked case-insensitively at line start.
_START = re.compile(
    r"^\s*\*{3}\s*START OF (THE|THIS) PROJECT GUTENBERG"
    r"|^\s*\*?END\*?\s*THE SMALL PRINT"
    r"|^\s*\*{3}\s*START OF THE COPYRIGHTED",
    re.IGNORECASE,
)
_END = re.compile(
    r"^\s*\*{3}\s*END OF (THE|THIS) PROJECT GUTENBERG"
    r"|^\s*END OF (THE |THIS )?PROJECT GUTENBERG"
    r"|^\s*\*{3}\s*END OF THE COPYRIGHTED",
    re.IGNORECASE,
)
_LEGALESE_START = "<<THIS ELECTRONIC VERSION OF"
_LEGALESE_END = "SERVICE THAT CHARGES FOR DOWNLOAD"

# Credits paragraphs placed right after the start marker (gutenbergr).
_CREDITS = re.compile(
    r"^\s*(produced by|e-?text prepared by|this e-?(text|book) was (prepared|produced) by"
    r"|prepared by|transcribed (from|by)|special thanks|note:\s|transcriber'?s note)",
    re.IGNORECASE,
)

# "[Illustration]", "[Illustration: Marley's Ghost]", possibly over several lines.
_ILLUSTRATION = re.compile(r"\[\s*Illustration\b[^\]]*\]", re.IGNORECASE)


def read_book_file(path: Path, errors: str = "strict") -> str:
    """Text of a book file in data/books/.

    Books saved on Windows before line endings were normalised have every line break
    doubled: a text with '\r\n' written in text mode becomes '\r\r\n' on disk. Each of
    these is read back as a single line break.
    """
    return path.read_bytes().replace(b"\r\r\n", b"\n").decode("utf-8-sig", errors=errors)


def normalize_newlines(text: str) -> str:
    """'\n' line endings only, whatever the text came with ('\r\n' from Gutenberg)."""
    return re.sub(r"\r\n?", "\n", text)


def normalize(text: str) -> str:
    """Unicode NFC, no BOM, '\n' line endings."""
    text = unicodedata.normalize("NFC", text.lstrip("﻿"))
    return "\n".join(text.splitlines())


_METADATA = re.compile(r"^(?P<key>Title|Author):\s*(?P<value>.+?)\s*$")


def extract_metadata(text: str) -> dict[str, str]:
    """Title and author from the Gutenberg header (before the start marker)."""
    found: dict[str, str] = {}
    for line in normalize(text).splitlines():
        if _START.match(line):
            break
        if (m := _METADATA.match(line)) and m.group("key").lower() not in found:
            found[m.group("key").lower()] = m.group("value")
    return found


def strip_boilerplate(text: str) -> str:
    """Keep only the body of a Project Gutenberg text.

    The body starts after the first start marker and ends at the first end
    marker after it. Files without markers are returned whole.
    """
    lines = normalize(text).splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if _START.match(line)), 0)
    end = next((i for i in range(start, len(lines)) if _END.match(lines[i])), len(lines))
    body = _drop_legalese(lines[start:end])
    return "\n".join(_drop_leading_credits(body))


def _drop_legalese(lines: list[str]) -> list[str]:
    out: list[str] = []
    inside = False
    for line in lines:
        if line.lstrip().startswith(_LEGALESE_START):
            inside = True
        if not inside:
            out.append(line)
        if inside and _LEGALESE_END in line:
            inside = False
    # An unterminated legalese block would eat the whole book: ignore it then.
    return lines if inside else out


def _drop_leading_credits(lines: list[str]) -> list[str]:
    """Drop credits paragraphs at the very top of the body."""
    i = 0
    while True:
        while i < len(lines) and not lines[i].strip():
            i += 1
        if i < len(lines) and _CREDITS.match(lines[i]):
            while i < len(lines) and lines[i].strip():
                i += 1
        else:
            return lines[i:]


def clean_chapter_text(text: str) -> str:
    """Light cleanup of a chapter body: illustrations, extra blank lines."""
    text = _ILLUSTRATION.sub("", text)
    lines = [line.rstrip() for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if not line and (not out or not out[-1]):
            continue  # collapse runs of blank lines, drop leading ones
        out.append(line)
    return "\n".join(out).strip("\n")
