"""Read an EPUB as plain text laid out like a Project Gutenberg TXT, so segmentation applies unchanged.

An EPUB is a ZIP of XHTML pages. META-INF/container.xml names the package file (OPF), whose
<spine> gives the reading order and whose <metadata> gives the title and author. Every block of
text (paragraph, heading, list item...) becomes one paragraph, with a blank line between blocks:
headings then stand alone on their line, as the heading detector expects.

Standard library only (zipfile, xml.etree, html.parser).
"""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree

CONTAINER = "META-INF/container.xml"
NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
}
XHTML_TYPES = {"application/xhtml+xml", "text/html"}
BLOCK_TAGS = {
    "p", "div", "section", "article", "blockquote", "pre", "li", "tr", "dt", "dd", "table",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "footer", "aside", "figure", "figcaption", "hr",
}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
SKIP_TAGS = {"head", "script", "style", "title"}


class EpubError(ValueError):
    """The file is not a readable EPUB."""


class _TextExtractor(HTMLParser):
    """Collect the text of an XHTML page as blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._current: list[str] = []
        self._skip = 0
        self._heading = 0

    def _flush(self) -> None:
        lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(self._current).split("\n"))
        block = "\n".join(line for line in lines if line)
        if block:
            self.blocks.append(block)
        self._current = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in SKIP_TAGS:
            self._skip += 1
        elif tag in BLOCK_TAGS:
            self._flush()
            self._heading += tag in HEADING_TAGS
        elif tag == "br":
            # Inside a heading ("CHAPTER I.<br/>Down the Rabbit-Hole") each part stands alone;
            # elsewhere a line break only ends the line.
            if self._heading:
                self._flush()
            else:
                self._current.append("\n")

    def handle_startendtag(self, tag: str, attrs) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in BLOCK_TAGS:
            self._flush()
            self._heading -= tag in HEADING_TAGS and self._heading > 0

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._current.append(data.replace("\n", " "))

    def close(self) -> None:
        super().close()
        self._flush()


def _page_blocks(xhtml: bytes) -> list[str]:
    parser = _TextExtractor()
    parser.feed(xhtml.decode("utf-8", errors="replace"))
    parser.close()
    return parser.blocks


def _first(root: ElementTree.Element, path: str) -> str | None:
    el = root.find(path, NS)
    return el.text.strip() if el is not None and el.text and el.text.strip() else None


def epub_to_text(data: bytes) -> str:
    """The book's text, with Title:/Author: lines on top as in a Gutenberg TXT."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        container = ElementTree.fromstring(z.read(CONTAINER))
        rootfile = container.find(".//c:rootfile", NS)
        if rootfile is None:
            raise EpubError("no package file in META-INF/container.xml")
        opf_path = rootfile.get("full-path", "")
        opf = ElementTree.fromstring(z.read(opf_path))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise EpubError(f"not a readable EPUB file ({e})") from e

    base = posixpath.dirname(opf_path)
    manifest = {
        item.get("id"): (posixpath.normpath(posixpath.join(base, unquote(item.get("href", "")))), item.get("media-type"))
        for item in opf.iterfind(".//opf:manifest/opf:item", NS)
    }
    blocks: list[str] = []
    for ref in opf.iterfind(".//opf:spine/opf:itemref", NS):
        href, media_type = manifest.get(ref.get("idref"), (None, None))
        if href and media_type in XHTML_TYPES and href in z.namelist():
            blocks += _page_blocks(z.read(href))
    if not blocks:
        raise EpubError("the EPUB has no readable text")

    header = []
    if title := _first(opf, ".//opf:metadata/dc:title"):
        header.append(f"Title: {title}")
    if author := _first(opf, ".//opf:metadata/dc:creator"):
        header.append(f"Author: {author}")
    parts = (["\n".join(header)] if header else []) + blocks
    return "\n\n".join(parts) + "\n"
