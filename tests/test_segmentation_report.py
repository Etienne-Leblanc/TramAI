from pathlib import Path

from typer.testing import CliRunner

from trame.cli import app
from trame.segmentation_report import (
    MARKER_SPAN,
    BookResult,
    ExpectedBook,
    evaluate,
    format_report,
    has_marker,
    load_expected,
)
from trame.gutenberg import strip_boilerplate
from trame.steps.s1_segment import segment
from tests.test_cli import write_config
from tests.test_library import gutenberg_text

REPO_EXPECTED = Path(__file__).resolve().parents[1] / "data" / "segmentation_expected.toml"


def expected(chapters, first="CHAPTER 1", last="CHAPTER 3", group="control"):
    return ExpectedBook(chapters=chapters, first=first, last=last, group=group)


def test_the_reference_corpus_file_is_valid():
    corpus = load_expected(REPO_EXPECTED)
    assert len(corpus) >= 14
    assert {e.group for e in corpus.values()} == {"control", "hard"}
    assert all(book_id == book_id.lower() and " " not in book_id for book_id in corpus)


def test_marker_in_heading_or_first_lines():
    unit = segment(strip_boilerplate(gutenberg_text("Moor")), min_words=10).chapters[0]
    assert has_marker(unit, "chapter  1")  # case and spaces do not matter
    assert has_marker(unit, "word1 word1")  # first lines of the text
    unit.text = "x" * MARKER_SPAN + " far away"
    assert not has_marker(unit, "far away")


def test_report_compares_counts_and_markers(config):
    books = config.paths.books_dir
    books.mkdir(parents=True)
    (books / "right.txt").write_text(gutenberg_text("Right"), encoding="utf-8")
    (books / "short.txt").write_text(gutenberg_text("Short"), encoding="utf-8")
    corpus = {
        "right": expected(3),
        "short": expected(4, last="CHAPTER 4", group="hard"),
        "absent": expected(2, group="hard"),
    }
    right, short, absent = evaluate(config, corpus)

    assert right.passed and (right.found, right.warnings) == (3, 0)
    assert (short.found, short.count_ok, short.first_ok, short.last_ok, short.passed) == (3, False, True, False, False)
    assert absent.error and absent.error.startswith("missing")

    report = format_report([right, short, absent])
    assert "control: 1/1 books fully right (1/1 with the right count)" in report
    assert "hard: 0/2 books fully right (0/2 with the right count)" in report
    assert "1 book(s) could not be read" in report
    assert "control: 0/1 books with doubts" in report
    assert "-1" in report.splitlines()[3]  # the 'short' row shows its difference


def test_seg_report_command(tmp_path):
    cfg = write_config(tmp_path)
    corpus = tmp_path / "expected.toml"
    corpus.write_text('[christmas-carol]\nchapters = 5\nfirst = "STAVE I"\nlast = "STAVE V"\ngroup = "control"\n')
    result = CliRunner().invoke(app, ["seg-report", "--expected", str(corpus), "--config", cfg])
    assert result.exit_code == 0, result.output
    assert "control: 1/1 books fully right" in result.output


def test_seg_report_rejects_a_bad_corpus_file(tmp_path):
    corpus = tmp_path / "expected.toml"
    corpus.write_text('[book]\nchapters = 0\nfirst = "a"\nlast = "b"\ngroup = "control"\n')
    result = CliRunner().invoke(app, ["seg-report", "--expected", str(corpus), "--config", write_config(tmp_path)])
    assert result.exit_code == 1
    assert "Error" in result.output


def test_book_result_needs_count_and_both_markers():
    exp = expected(3)
    assert BookResult("b", exp, found=3, first_ok=True, last_ok=True).passed
    assert not BookResult("b", exp, found=3, first_ok=True, last_ok=False).passed
    assert not BookResult("b", exp, error="missing").passed


def test_report_lists_the_doubts(config):
    books = config.paths.books_dir
    books.mkdir(parents=True)
    (books / "gap.txt").write_text(gutenberg_text("Gap").replace("CHAPTER 3", "CHAPTER 5"), encoding="utf-8")
    [result] = evaluate(config, {"gap": expected(3, last="CHAPTER 5", group="hard")})
    assert result.source == "headings" and result.doubts == ("1 gap(s) in the chapter numbering",)
    report = format_report([result])
    assert "hard: 1/1 books with doubts" in report
    assert "  gap: 1 gap(s) in the chapter numbering" in report
