from trame.gutenberg import clean_chapter_text, normalize_newlines, read_book_file, strip_boilerplate


def test_modern_markers_and_credits():
    text = (
        "﻿The Project Gutenberg eBook of Test\r\nTitle: Test\r\n\r\n"
        "*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\r\n\r\n"
        "Produced by Jane Doe and the Online\r\nDistributed Proofreading Team\r\n\r\n"
        "Transcribed from the 1843 edition\r\n\r\n"
        "TEST BOOK\r\n\r\nBody text.\r\n"
        "*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\r\nLicense text.\r\n"
    )
    assert strip_boilerplate(text) == "TEST BOOK\n\nBody text."


def test_old_small_print_header_and_end_line():
    text = (
        "**The Project Gutenberg Etext of Test**\n*SMALL PRINT!\nlegal\n"
        "*END*THE SMALL PRINT! FOR PUBLIC DOMAIN ETEXTS*Ver.04.29.93*END*\n\n"
        "Body.\n\nEnd of the Project Gutenberg Etext of Test\nmore\n"
    )
    assert strip_boilerplate(text).strip() == "Body."


def test_legalese_block_is_skipped():
    text = (
        "*** START OF THIS PROJECT GUTENBERG EBOOK X ***\nBefore.\n"
        "<<THIS ELECTRONIC VERSION OF THE COMPLETE WORKS IS COPYRIGHT\n"
        "blah\nSERVICE THAT CHARGES FOR DOWNLOAD TIME OR FOR MEMBERSHIP.>>\nAfter.\n"
    )
    assert strip_boilerplate(text) == "Before.\nAfter."


def test_unterminated_legalese_keeps_text():
    text = "Before.\n<<THIS ELECTRONIC VERSION OF X\nAfter.\n"
    assert "After." in strip_boilerplate(text)


def test_credits_later_in_the_book_are_kept():
    text = "*** START OF THE PROJECT GUTENBERG EBOOK X ***\n\nStory.\n\nProduced by the village choir.\n"
    assert "Produced by the village choir." in strip_boilerplate(text)


def test_no_markers():
    assert strip_boilerplate("Just a book.\nTwo lines.") == "Just a book.\nTwo lines."


def test_clean_chapter_text():
    text = "\n\nFirst.\n\n[Illustration: Marley's\nGhost]\n\n\n\nSecond.   \n[Illustration]\n"
    assert clean_chapter_text(text) == "First.\n\nSecond."


def test_extract_metadata():
    from trame.gutenberg import extract_metadata

    text = (
        "The Project Gutenberg eBook of X\r\n\r\nTitle: A Christmas Carol\r\n\r\nAuthor: Charles Dickens\r\n"
        "*** START OF THE PROJECT GUTENBERG EBOOK X ***\r\nTitle: Not this one\r\n"
    )
    assert extract_metadata(text) == {"title": "A Christmas Carol", "author": "Charles Dickens"}
    assert extract_metadata("no header") == {}


def test_line_endings():
    assert normalize_newlines("a\r\nb\rc\n") == "a\nb\nc\n"


def test_book_file_with_doubled_line_breaks(tmp_path):
    # A "\r\n" text written in text mode on Windows: every break doubled on disk.
    path = tmp_path / "book.txt"
    path.write_bytes("\ufeffCHAPTER I\r\r\n\r\r\nOne line\r\r\nnext line\r\r\n".encode("utf-8"))
    assert read_book_file(path) == "CHAPTER I\n\nOne line\nnext line\n"
    path.write_bytes(b"CHAPTER I\r\n\r\nOne line\r\n")  # ordinary files are untouched
    assert read_book_file(path).splitlines() == ["CHAPTER I", "", "One line"]
