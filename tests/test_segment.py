import pytest

from trame.pipeline import PipelineError, RunContext, StepStatus, run_step
from trame.steps import s1_segment
from trame.steps.s1_segment import segment


def words(n: int, word: str = "lorem") -> str:
    """n words wrapped on several lines."""
    return "\n".join(" ".join([word] * 10) for _ in range(n // 10))


def gutenberg(body: str) -> str:
    return (
        "The Project Gutenberg eBook of Test\n\nTitle: Test\n\n"
        "*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n"
        f"{body}\n"
        "*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\n\n"
        "Section 1. General Terms of Use.\n\nCHAPTER I\n\n" + words(300, "license")
    )


def test_staves_with_preface_and_contents():
    body = (
        "PREFACE\n\nA short preface.\n\nCONTENTS\n\n"
        "Stave   I: Marley's Ghost\nStave  II: The First of the Three Spirits\n\n\n"
        f"STAVE I:  MARLEY'S GHOST\n\n{words(300, 'marley')}\n\n\n"
        f"STAVE II:  THE FIRST OF THE THREE SPIRITS\n\n{words(250, 'spirit')}\n"
    )
    from trame.gutenberg import strip_boilerplate

    result = segment(strip_boilerplate(gutenberg(body)), min_words=200)
    assert [(s.heading.text, s.heading.title) for s in result.chapters] == [
        ("STAVE I:  MARLEY'S GHOST", "MARLEY'S GHOST"),
        ("STAVE II:  THE FIRST OF THE THREE SPIRITS", "THE FIRST OF THE THREE SPIRITS"),
    ]
    assert set(result.chapters[0].text.split()) == {"marley"}
    assert result.chapters[1].word_count == 250
    assert result.warnings == []


def test_table_of_contents_one_entry_per_paragraph():
    toc = "\n\n".join(f"CHAPTER {n}" for n in range(1, 4))
    body = "\n\n".join(f"CHAPTER {n}\n\n{words(200)}" for n in range(1, 4))
    result = segment(f"CONTENTS\n\n{toc}\n\n{body}", min_words=200)
    assert [s.heading.number for s in result.chapters] == [1, 2, 3]
    assert all(s.word_count == 200 for s in result.chapters)


def test_short_chapter_is_kept_with_warning():
    text = f"CHAPTER 1\n\n{words(300)}\n\nCHAPTER 2\n\n{words(20)}\n\nCHAPTER 3\n\n{words(300)}"
    result = segment(text, min_words=200)
    assert [s.word_count for s in result.chapters] == [300, 20, 300]
    assert result.warnings == ["Short chapter (20 words): 'CHAPTER 2'"]


def test_parts_and_end_matter():
    text = (
        f"BOOK I\n\nCHAPTER I\n\n{words(200, 'a')}\n\nCHAPTER II\n\n{words(200, 'b')}\n\n"
        f"BOOK II\n\nCHAPTER I\n\n{words(200, 'c')}\n\nTHE END\n\nFOOTNOTES\n\n[1] A note."
    )
    result = segment(text, min_words=200)
    assert [(s.part, s.heading.text) for s in result.chapters] == [
        ("BOOK I", "CHAPTER I"), ("BOOK I", "CHAPTER II"), ("BOOK II", "CHAPTER I"),
    ]
    assert set(result.chapters[2].text.split()) == {"c"}
    assert result.warnings == []


def write_book(config, book_id, text):
    path = config.book_path(book_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_step_writes_chapters_and_index(config):
    body = "".join(f"CHAPTER {n}\n\n{words(200, f'w{n}')}\n\n" for n in range(1, 4))
    write_book(config, "book", gutenberg(body))
    ctx = RunContext(book_id="book", config=config)

    assert run_step(s1_segment.STEP, ctx) is StepStatus.RAN
    index = s1_segment.load_index(ctx)
    assert [c.number for c in index.chapters] == [1, 2, 3]
    assert index.get(2).file == "chapters/chapter_02.txt"
    assert set((ctx.run_dir / index.get(2).file).read_text(encoding="utf-8").split()) == {"w2"}
    assert run_step(s1_segment.STEP, ctx) is StepStatus.SKIPPED


def test_force_removes_stale_chapter_files(config):
    write_book(config, "book", "".join(f"CHAPTER {n}\n\n{words(200)}\n\n" for n in range(1, 4)))
    run_step(s1_segment.STEP, RunContext(book_id="book", config=config))
    write_book(config, "book", "".join(f"CHAPTER {n}\n\n{words(200)}\n\n" for n in range(1, 3)))
    ctx = RunContext(book_id="book", config=config, force=True)
    run_step(s1_segment.STEP, ctx)
    assert sorted(p.name for p in s1_segment.chapters_dir(ctx).iterdir()) == ["chapter_01.txt", "chapter_02.txt"]


def test_missing_book(config):
    with pytest.raises(PipelineError, match="Book not found"):
        run_step(s1_segment.STEP, RunContext(book_id="nope", config=config))


def test_book_without_headings(config):
    write_book(config, "book", words(500))
    with pytest.raises(PipelineError, match="No chapter heading"):
        run_step(s1_segment.STEP, RunContext(book_id="book", config=config))


def test_step_reads_a_book_with_doubled_line_breaks(config):
    body = "".join(f"CHAPTER {n}.\nThe Title\n\n{words(200, f'w{n}')}\n\n" for n in range(1, 4))
    path = config.book_path("book")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gutenberg(body).replace("\n", "\r\r\n").encode("utf-8"))
    ctx = RunContext(book_id="book", config=config)
    run_step(s1_segment.STEP, ctx)
    index = s1_segment.load_index(ctx)
    assert [(c.number, c.title) for c in index.chapters] == [(1, "The Title"), (2, "The Title"), (3, "The Title")]


def test_collection_without_numbers_follows_its_table_of_contents():
    titles = ["THE SUFFRAGIST", "THE POET AND THE CHEESE", "THE THING"]
    body = "Contents\n\n" + "\n\n".join(titles) + "\n\n\n\n"
    body += "".join(f"{t}\n\n{words(200, f'w{n}')}\n\n" for n, t in enumerate(titles))
    result = segment(body, min_words=100)
    assert result.source == "contents"
    assert [c.heading.text for c in result.chapters] == titles
    assert set(result.chapters[1].text.split()) == {"w1"}
    assert result.doubts == []


def test_numbered_sections_inside_stories_follow_the_table_of_contents():
    stories = ["THE CONE", "THE MOTH"]
    body = "CONTENTS\n\n" + "\n\n".join(f"{n}. {t}" for n, t in zip(["I", "II"], stories)) + "\n\n\n\n"
    for n, t in zip(["I", "II"], stories):
        sections = "".join(f"{s}.\n\n{words(100)}\n\n" for s in ["I", "II", "III"])
        body += f"{n}.\n\n{t}.\n\n{sections}"
    result = segment(body, min_words=100)
    assert result.source == "contents"
    assert [c.heading.text for c in result.chapters] == ["I. THE CONE.", "II. THE MOTH."]
    assert [c.heading.title for c in result.chapters] == ["THE CONE.", "THE MOTH."]


def test_clean_numbered_headings_win_over_the_table_but_the_disagreement_is_a_doubt():
    body = "CONTENTS\n\nCHAPTER I\nCHAPTER II\n\n\n"
    body += "".join(f"CHAPTER {n}\n\n{words(200)}\n\n" for n in ["I", "II", "III"])
    result = segment(body, min_words=100)
    assert (result.source, len(result.chapters)) == ("headings", 3)
    assert result.doubts == ["The table of contents has 2 entries for 3 chapters"]


def test_doubts():
    assert segment(words(300), min_words=100).doubts == ["0 chapter(s) found"]
    gaps = "".join(f"CHAPTER {n}\n\n{words(200)}\n\n" for n in [1, 2, 5])
    assert segment(gaps, min_words=100).doubts == ["1 gap(s) in the chapter numbering"]
    big = f"CHAPTER 1\n\n{words(200)}\n\nCHAPTER 2\n\n{words(200)}\n\nCHAPTER 3\n\n{words(900)}\n\n"
    assert segment(big, min_words=100).doubts == ["One chapter holds most of the book: 'CHAPTER 3'"]
