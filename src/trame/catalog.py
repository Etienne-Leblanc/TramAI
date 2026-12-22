"""Project Gutenberg catalog: search in English books, resolve links, download plain text.

Search uses Gutenberg's own OPDS feed (Atom XML), read with the standard library.
Only gutenberg.org is ever contacted.
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass

BASE = "https://www.gutenberg.org"
SEARCH_URL = BASE + "/ebooks/search.opds/?query={query}&start_index={start}"
PAGE_SIZE = 25  # entries per page of the feed
TEXT_URL = BASE + "/cache/epub/{id}/pg{id}.txt"
TIMEOUT_S = 30
USER_AGENT = "trame-sonore/0.1"
ATOM = "{http://www.w3.org/2005/Atom}"

Fetch = Callable[[str], bytes]

_ENTRY_ID = re.compile(r"/ebooks/(\d+)\.opds$")
_DOWNLOADS = re.compile(r"^[\d,]+ downloads?$")  # shown instead of an author for some books
_LINK_ID = re.compile(r"/(?:ebooks|files|cache/epub)/(\d+)(?:[/.]|$)")


class CatalogError(Exception):
    """Gutenberg could not be reached, or the link is not a Gutenberg book."""


@dataclass(frozen=True)
class CatalogEntry:
    ebook_id: int
    title: str
    author: str

    @property
    def label(self) -> str:
        return f"{self.title} — {self.author}" if self.author else self.title


def http_get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            return response.read()
    except OSError as e:
        raise CatalogError(f"Project Gutenberg could not be reached: {e}") from e


def _author(content: str) -> str:
    content = " ".join(content.split())
    return "" if _DOWNLOADS.match(content) else content


def search(query: str, page: int = 0, fetch: Fetch = http_get) -> list[CatalogEntry]:
    """English books matching `query`, one page of the feed (Gutenberg's relevance order).

    An empty list means there are no more results.
    """
    query = query.strip()
    if not query:
        return []
    url = SEARCH_URL.format(query=urllib.parse.quote_plus(f"{query} l.en"), start=page * PAGE_SIZE + 1)
    try:
        feed = ET.fromstring(fetch(url))
    except ET.ParseError as e:
        raise CatalogError(f"Unexpected answer from Project Gutenberg: {e}") from e
    entries = []
    for entry in feed.iter(f"{ATOM}entry"):
        match = _ENTRY_ID.search(entry.findtext(f"{ATOM}id", ""))
        if not match:
            continue  # "Authors", "Subjects" and other navigation entries
        entries.append(
            CatalogEntry(
                ebook_id=int(match.group(1)),
                title=" ".join(entry.findtext(f"{ATOM}title", "").split()),
                author=_author(entry.findtext(f"{ATOM}content", "")),
            )
        )
    return entries


def ebook_id_from_url(url: str) -> int:
    """The book number of a gutenberg.org link (book page or text file)."""
    parsed = urllib.parse.urlparse(url.strip() if "://" in url else "https://" + url.strip())
    host = (parsed.hostname or "").lower()
    if host != "gutenberg.org" and not host.endswith(".gutenberg.org"):
        raise CatalogError("Only links to gutenberg.org are accepted")
    match = _LINK_ID.search(parsed.path)
    if not match:
        raise CatalogError(f"No book number in this link: {url}")
    return int(match.group(1))


def download_text(ebook_id: int, fetch: Fetch = http_get) -> str:
    data = fetch(TEXT_URL.format(id=ebook_id))
    text = data.decode("utf-8-sig", errors="replace")
    if "PROJECT GUTENBERG" not in text.upper():
        raise CatalogError(f"Book #{ebook_id} has no plain text version on Project Gutenberg")
    return text
