import io
import zipfile

import pytest

from trame.epub import EpubError, epub_to_text
from trame.library import add_book, read_upload

WORDS = " ".join(["word"] * 260)


def page(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
        f"<head><title>ignored</title><style>p {{ x: 1 }}</style></head><body>{body}</body></html>"
    )


def make_epub(pages: dict[str, str], spine: list[str], title="The Silent Moor", author="Jane Doe") -> bytes:
    manifest = "".join(
        f'<item id="{name}" href="text/{name}.xhtml" media-type="application/xhtml+xml"/>' for name in pages
    )
    itemrefs = "".join(f'<itemref idref="{name}"/>' for name in spine)
    opf = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator></metadata>"
        f'<manifest>{manifest}<item id="css" href="style.css" media-type="text/css"/></manifest>'
        f"<spine>{itemrefs}</spine></package>"
    )
    container = (
        '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
        "</rootfiles></container>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/style.css", "p {}")
        for name, body in pages.items():
            z.writestr(f"OEBPS/text/{name}.xhtml", page(body))
    return buf.getvalue()


BOOK = {
    "ch2": f"<h2>CHAPTER II.<br/>The Pool of Tears</h2><p>{WORDS}</p>",
    "front": "<h1>The Silent Moor</h1><p>by Jane Doe</p>",
    "ch1": f"<h2>CHAPTER I.<br/>Down the Hill</h2><p>First &amp; second\nline,<br/>then a break.</p><p>{WORDS}</p>",
    "ch3": f"<h2>CHAPTER III.</h2><div><p>{WORDS}</p></div>",
}
SPINE = ["front", "ch1", "ch2", "ch3"]


def test_text_follows_the_spine_with_one_block_per_line():
    text = epub_to_text(make_epub(BOOK, SPINE))
    assert text.startswith("Title: The Silent Moor\nAuthor: Jane Doe\n\nThe Silent Moor\n\nby Jane Doe\n\n")
    assert "CHAPTER I.\n\nDown the Hill\n\nFirst & second line,\nthen a break.\n\n" in text
    assert text.index("CHAPTER I.") < text.index("CHAPTER II.") < text.index("CHAPTER III.")
    assert "ignored" not in text and "x: 1" not in text  # head and style are skipped


def test_uploaded_epub_is_segmented(config, tmp_path):
    path = tmp_path / "moor.epub"
    path.write_bytes(make_epub(BOOK, SPINE))
    info, added = add_book(config, read_upload(path), path.stem)
    assert added
    assert (info.title, info.author, info.chapter_count) == ("The Silent Moor", "Jane Doe", 3)


def test_not_an_epub(tmp_path):
    with pytest.raises(EpubError, match="not a readable EPUB"):
        epub_to_text(b"just some text")
    with pytest.raises(EpubError, match="no readable text"):
        epub_to_text(make_epub({"ch1": "<p> </p>"}, ["ch1"]))
