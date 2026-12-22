from trame.headings import find_candidates
from trame.skeleton import Contents, align_contents, find_contents, find_skeleton


def lines(*blocks: str) -> list[str]:
    """Blocks separated by blank lines."""
    return "\n\n".join(blocks).splitlines()


def prose(n: int = 30, word: str = "lorem") -> str:
    return "\n".join(" ".join([word] * 10) for _ in range(n // 10))


def skeleton(text_lines: list[str]):
    return find_skeleton(text_lines, find_candidates(text_lines))


# --- Table of contents ------------------------------------------------------------


def test_contents_entries_without_page_numbers_parts_or_preface():
    book = lines(
        "CONTENTS.",
        "PAGE",
        "PREFACE                          v",
        "PART ONE                         1",
        "MY GREAT TRICK                   3",
        "A RAILWAY ACCIDENT?             35",
        "_The Lost Letter_ ........... 50",
        "\n\nFIRST LINE OF THE BOOK",
        prose(),
    )
    contents = find_contents(book)
    assert contents.entries == ["MY GREAT TRICK", "A RAILWAY ACCIDENT?", "The Lost Letter"]
    assert book[contents.end_line - 1] == "" and contents.end_line < book.index("FIRST LINE OF THE BOOK")


def test_contents_end_at_a_wider_gap_or_at_prose():
    # Entries one under the other: two blank lines end the table.
    book = "Contents\n\nI\nII\nIII\n\n\nOnce again\nto my wife\n\nI\n\n" + prose()
    assert find_contents(book.splitlines()).entries == ["I", "II", "III"]
    # A line that is neither a heading nor a title ends it too.
    book = "Contents\n\nTHE CONE\nTHE MOTH\nIt was a dark and stormy night, said the man.\n"
    assert find_contents(book.splitlines()).entries == ["THE CONE", "THE MOTH"]
    # So does another list.
    book = "CONTENTS\n\nTHE CONE\nTHE MOTH\n\nLIST OF ILLUSTRATIONS\n\nThe Moth at Night\n"
    assert find_contents(book.splitlines()).entries == ["THE CONE", "THE MOTH"]


def test_two_line_entries_are_joined_only_when_every_chapter_has_its_title():
    book = "CONTENTS\n\nCHAPTER I\n_The One Thing Needful_   3\nCHAPTER II\n_Murdering the Innocents_   4\n\n\n"
    assert find_contents(book.splitlines()).entries == [
        "CHAPTER I The One Thing Needful", "CHAPTER II Murdering the Innocents"
    ]
    # A collection: stories, then their chapters.
    book = "CONTENTS\n\nTHE BEQUEST\nCHAPTER I\nCHAPTER II\nA DOG'S TALE\n\n\n"
    assert find_contents(book.splitlines()).entries == ["THE BEQUEST", "CHAPTER I", "CHAPTER II", "A DOG'S TALE"]


def test_no_contents():
    assert find_contents(lines("CHAPTER I", prose())) is None
    assert find_contents(lines("Contents", "Volume I.", "Volume II.", prose())) is None  # parts only


# --- Skeleton ------------------------------------------------------------------------


def test_skeleton_lines():
    book = lines(
        "THE CONE", prose(30, "a"),
        "I.", "THE JILTING OF JANE.", prose(20, "b"),
        "Down the Rabbit-Hole", prose(10, "c"),
        '"Why not?"', "Yes, I will come tomorrow", prose(10, "d"),
    )
    sk = skeleton(book)
    assert [s.text for s in sk] == ["THE CONE", "I. THE JILTING OF JANE.", "Down the Rabbit-Hole"]
    cone, jane, rabbit = sk
    assert jane.heading is not None and jane.end_line == jane.line + 2  # numeral and title: one line
    assert cone.heading is None and cone.words_after == 30
    assert cone.preview == " ".join(["a"] * 12)
    assert rabbit.words_after == 10 + 2 + 5 + 10  # up to the end: dialogue and prose are not skeleton lines


# --- Alignment ---------------------------------------------------------------------


def test_alignment_in_order_after_the_table():
    book = lines(
        "CONTENTS", "I. THE CONE", "II. THE AVU OBSERVATORY", "III. THE MOTH: A STUDY",
        "\n", "THE CONE", prose(), "THE MOTH", prose(),  # "THE MOTH" before its turn: not the third entry
        "I.", "THE CONE.", prose(),
        "II.", "IN THE AVU OBSERVATORY.", prose(),
        "III.", "THE MOTH: A STUDY", prose(),
    )
    contents = find_contents(book)
    matched = align_contents(contents, skeleton(book))
    assert [s.text for s in matched] == ["THE CONE", "II. IN THE AVU OBSERVATORY.", "III. THE MOTH: A STUDY"]


def test_alignment_needs_every_entry():
    book = lines("THE CONE", prose(), "THE MOTH", prose())
    assert align_contents(Contents(["THE CONE", "THE MOTH", "THE DOOR"], -1), skeleton(book)) is None
    assert len(align_contents(Contents(["THE CONE", "THE MOTH"], -1), skeleton(book))) == 2


def test_a_chapter_number_is_not_a_page_number():
    book = "CONTENTS\n\nPreface   vii\nCHAPTER   XI   The Cone   45\nCHAPTER   XII\n\n\n"
    assert find_contents(book.splitlines()).entries == ["CHAPTER   XI   The Cone", "CHAPTER   XII"]


def test_a_heading_may_run_over_a_few_lines():
    book = lines("THE PARABLES.\nXXXVII-LXXI.", prose(), "ONE\nTWO\nTHREE\nFOUR", prose())
    [parables] = skeleton(book)  # four lines in capitals are a paragraph, not a heading
    assert (parables.text, parables.end_line - parables.line) == ("THE PARABLES. XXXVII-LXXI.", 1)
