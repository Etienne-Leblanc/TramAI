import pytest

from trame.headings import find_candidates, number_value, parse_heading, select_headings, sequence_warnings


def lines(*blocks: str) -> list[str]:
    """Blocks separated by blank lines."""
    return "\n\n".join(blocks).splitlines()


@pytest.mark.parametrize(
    ("token", "value"),
    [("12", 12), ("XLII", 42), ("iv", 4), ("MCMXC", 1990), ("one", 1), ("Twenty-One", 21),
     ("twenty one", 21), ("the First", 1), ("THIRD", 3), ("forty-second", 42), ("last", None)],
)
def test_number_value(token, value):
    assert number_value(token) == value


@pytest.mark.parametrize(
    ("line", "style", "number", "title"),
    [
        ("CHAPTER I.", "chapter", 1, ""),
        ("Chapter 12", "chapter", 12, ""),
        ("CHAPTER XLII. The Return", "chapter", 42, "The Return"),
        ("STAVE I:  MARLEY'S GHOST", "stave", 1, "MARLEY'S GHOST"),
        ("STAVE ONE. MARLEY'S GHOST", "stave", 1, "MARLEY'S GHOST"),
        ("Chapter Twenty-One: Fog", "chapter", 21, "Fog"),
        ("CHAPTER THE FIRST", "chapter", 1, ""),
        ("Chapter 3 — Night", "chapter", 3, "Night"),
        ("Letter 4", "letter", 4, ""),
        ("II. THE OPEN ROAD", "roman-title", 2, "THE OPEN ROAD"),
        ("XIV", "roman", 14, ""),
        ("7.", "arabic", 7, ""),
        ("C H A P. XII", "chapter", 12, ""),
        ("CHAP. III.", "chapter", 3, ""),
        ("C H A P. XVLIII", "chapter", 58, ""),  # malformed numeral, still a chapter after the keyword
    ],
)
def test_heading_forms(line, style, number, title):
    [h] = find_candidates(lines("Text before.", line, "Text after."))
    assert (h.kind, h.style, h.number, h.title) == ("chapter", style, number, title)


@pytest.mark.parametrize("line", ["Chapter Mary was late.", "Chapter Dickens", "Chapter onerous", "Mild", "I am here."])
def test_not_headings(line):
    assert find_candidates(lines("Text before.", line, "Text after.")) == []


def test_heading_must_stand_alone():
    text = ["Some prose", "CHAPTER I", "", "more"]
    assert find_candidates(text) == []


def test_title_on_the_next_line():
    [h] = find_candidates(lines("x", "CHAPTER I.\nTHE BEGINNING", "Body."))
    assert (h.title, h.text, h.end_line) == ("THE BEGINNING", "CHAPTER I. THE BEGINNING", 3)
    [h] = find_candidates(lines("x", "CHAPTER II.", "THE MIDDLE", "Body."))
    assert h.title == "THE MIDDLE"
    [h] = find_candidates(lines("x", "CHAPTER III.", "Body is a sentence, not a title."))
    assert h.title == ""


def test_mixed_case_title_under_a_keyword_heading():
    [h] = find_candidates(lines("x", "CHAPTER I.\nDown the Rabbit-Hole", "Body."))
    assert (h.title, h.end_line) == ("Down the Rabbit-Hole", 3)
    [h] = find_candidates(lines("x", "CHAPTER XI.\nWho Stole the Tarts?", "Body."))
    assert h.title == "Who Stole the Tarts?"
    # A sentence right under the heading is not a title, and a bare numeral needs a title in capitals.
    assert find_candidates(lines("x", "CHAPTER II.\nIt was a dark night.", "Body.")) == []
    assert find_candidates(lines("x", "II.\nDown the Road", "Body.")) == []


def test_part_headings():
    [h] = find_candidates(lines("x", "BOOK THE FIRST", "y"))
    assert (h.kind, h.style, h.number) == ("part", "book", 1)


def test_keyword_headings_win_over_bare_numerals():
    hs = select_headings(find_candidates(lines("CHAPTER I", "text", "1", "text", "2", "text", "CHAPTER II", "t")))
    assert [h.text for h in hs] == ["CHAPTER I", "CHAPTER II"]


def test_dominant_keywordless_style():
    hs = select_headings(find_candidates(lines("I", "t", "II", "t", "III", "t", "1", "t")))
    assert [h.text for h in hs] == ["I", "II", "III"]


def test_part_headings_become_chapters_when_alone():
    hs = select_headings(find_candidates(lines("PART ONE", "t", "PART TWO", "t")))
    assert [(h.kind, h.number) for h in hs] == [("chapter", 1), ("chapter", 2)]


def test_sequence_warnings():
    ok = select_headings(find_candidates(lines(
        "Letter 1", "t", "Letter 2", "t", "Chapter 1", "t", "Chapter 2", "t",
        "BOOK II", "t", "Chapter 1", "t",
    )))
    assert sequence_warnings(ok) == []
    gap = select_headings(find_candidates(lines("Chapter 1", "t", "Chapter 2", "t", "Chapter 4", "t")))
    assert sequence_warnings(gap) == ["Chapter number 4 where 3 was expected: 'Chapter 4'"]


def test_numbering_may_go_on_across_parts():
    hs = select_headings(find_candidates(lines("PART 1", "Chapter 1", "t", "Chapter 2", "t", "PART 2", "Chapter 3", "t")))
    assert sequence_warnings(hs) == []


def test_parse_heading():
    h = parse_heading("  CHAPTER IV. The Return")
    assert (h.kind, h.style, h.number, h.title, h.text) == ("chapter", "chapter", 4, "The Return", "CHAPTER IV. The Return")
    assert parse_heading("BOOK THE FIRST. SOWING").kind == "part"
    assert parse_heading("The Lost Letter") is None
