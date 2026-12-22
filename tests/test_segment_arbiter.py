from pathlib import Path

import pytest
from typer.testing import CliRunner

from trame.cli import app
from trame.pipeline import PipelineError, RunContext, run_step
from trame.schemas import SegmentArbiterOutput
from trame.segment_arbiter import CACHE_FILE, check_units, skeleton_listing
from trame.segmentation_report import ARBITER_RUN_ID, ExpectedBook, evaluate
from trame.skeleton import SkeletonLine
from trame.steps import s1_segment
from tests.fakes import FakeLLM
from tests.test_cli import write_config

REPO_PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
SECTIONS = ["THE WATCHERS", "THE PARABLES", "THE VISIONS"]


def words(n: int, word: str = "lorem") -> str:
    return "\n".join(" ".join([word] * 10) for _ in range(n // 10))


def gutenberg(body: str) -> str:
    return (
        "Title: Visions\nAuthor: Jane Doe\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\n"
        f"{body}\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\n"
    )


def titled_sections() -> str:
    """Three sections whose titles have no number: the code finds no chapter."""
    return gutenberg("".join(f"{t}\n\n{words(300, f'w{n}')}\n\n" for n, t in enumerate(SECTIONS)))


def numbering_gap() -> str:
    return gutenberg("".join(f"CHAPTER {n}\n\n{words(300)}\n\n" for n in [1, 2, 4]))


def answer(decision="replace", starts=(1, 2, 3)):
    return SegmentArbiterOutput(structure="Three titled sections.", decision=decision, unit_starts=list(starts))


@pytest.fixture
def config(config):
    """The arbiter on, with the repo prompts."""
    paths = config.paths.model_copy(update={"prompts_dir": REPO_PROMPTS})
    return config.model_copy(update={"paths": paths, "segment": config.segment.model_copy(update={"arbiter": True})})


def add(config, text, book_id="book"):
    path = config.book_path(book_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return RunContext(book_id=book_id, config=config)


def use(monkeypatch, llm):
    monkeypatch.setattr("trame.segment_arbiter.make_llm_client", lambda cfg, costs: llm)
    return llm


# --- Listing and checks --------------------------------------------------------------


def line(n: int, words_after: int = 100, text: str = "TITLE") -> SkeletonLine:
    return SkeletonLine(n, n, text, None, words_after, "first words after")


def test_skeleton_listing():
    listing = skeleton_listing([line(3, 120, "THE WATCHERS"), line(9, 40, "X" * 200)], proposed_lines={9})
    first, second = listing.splitlines()
    assert first == "1 | 120 |   | THE WATCHERS | first words after"
    assert second.startswith("2 | 40 | * | XXX") and second.split(" | ")[3].endswith("…")


def test_check_units():
    skeleton = [line(n, 100) for n in range(10)]
    assert check_units(answer("keep", []), skeleton) == []
    assert check_units(answer(starts=[2, 5]), skeleton) == []
    assert "at least two" in check_units(answer(starts=[2]), skeleton)[0]
    assert "Unknown skeleton ids: [11]" in check_units(answer(starts=[2, 11]), skeleton)[0]
    assert "strictly increasing" in check_units(answer(starts=[5, 2]), skeleton)[0]
    assert "cover only 30%" in check_units(answer(starts=[8, 9]), skeleton)[0]


# --- Step 1 ------------------------------------------------------------------------------


def test_step_1_asks_the_arbiter_when_unsure(config, monkeypatch):
    llm = use(monkeypatch, FakeLLM(lambda step, user, out: answer()))
    ctx = add(config, titled_sections())
    run_step(s1_segment.STEP, ctx)

    index = s1_segment.load_index(ctx)
    assert [c.heading for c in index.chapters] == SECTIONS
    assert (index.segmentation, index.arbiter, index.doubts) == ("arbiter", "replaced", ["0 chapter(s) found"])
    assert set((ctx.run_dir / index.get(2).file).read_text(encoding="utf-8").split()) == {"w1"}

    [(step, system, user)] = llm.calls
    assert step == "segment_arbiter" and "skeleton" in system
    assert "- 0 chapter(s) found" in user and "1 | 300 |   | THE WATCHERS | w0 w0" in user
    assert "Book: Visions, by Jane Doe" in user

    # The verdict is cached: forcing the step again does not pay twice.
    run_step(s1_segment.STEP, RunContext(book_id="book", config=config, force=True))
    assert len(llm.calls) == 1 and (ctx.run_dir / CACHE_FILE).is_file()
    assert s1_segment.load_index(ctx).segmentation == "arbiter"


def test_the_arbiter_may_keep_the_code_chapters(config, monkeypatch):
    use(monkeypatch, FakeLLM(lambda step, user, out: answer("keep", [])))
    ctx = add(config, numbering_gap())
    run_step(s1_segment.STEP, ctx)
    index = s1_segment.load_index(ctx)
    assert (len(index.chapters), index.segmentation, index.arbiter) == (3, "headings", "kept")
    assert index.doubts == ["1 gap(s) in the chapter numbering"]


def test_a_rejected_answer_gets_one_retry(config, monkeypatch):
    answers = iter([answer(starts=[3, 1]), answer()])
    llm = use(monkeypatch, FakeLLM(lambda step, user, out: next(answers)))
    ctx = add(config, titled_sections())
    run_step(s1_segment.STEP, ctx)
    assert s1_segment.load_index(ctx).arbiter == "replaced"
    assert "strictly increasing" in llm.calls[1][2]


def test_when_the_arbiter_fails_the_code_chapters_are_kept(config, monkeypatch):
    use(monkeypatch, FakeLLM(lambda step, user, out: answer(starts=[9, 1])))  # wrong twice
    ctx = add(config, numbering_gap())
    run_step(s1_segment.STEP, ctx)
    index = s1_segment.load_index(ctx)
    assert (len(index.chapters), index.segmentation, index.arbiter) == (3, "headings", "failed")
    assert any(w.startswith("Segmentation arbiter failed") for w in index.warnings)
    assert not (ctx.run_dir / CACHE_FILE).exists()


def test_without_a_key_a_book_with_no_chapter_still_fails_clearly(config):
    # The autouse guard plays the missing key: the arbiter fails, and no chapter is found.
    with pytest.raises(PipelineError, match="No chapter heading"):
        run_step(s1_segment.STEP, add(config, titled_sections()))


def test_no_call_without_doubt_or_when_the_arbiter_is_off(config, monkeypatch):
    llm = use(monkeypatch, FakeLLM(lambda step, user, out: answer()))
    run_step(s1_segment.STEP, add(config, gutenberg("".join(f"CHAPTER {n}\n\n{words(300)}\n\n" for n in [1, 2, 3]))))
    off = config.model_copy(update={"segment": config.segment.model_copy(update={"arbiter": False})})
    run_step(s1_segment.STEP, add(off, numbering_gap(), "gap"))
    assert llm.calls == []
    index = s1_segment.load_index(RunContext(book_id="gap", config=off))
    assert (index.arbiter, index.doubts) == (None, ["1 gap(s) in the chapter numbering"])


# --- Segmentation report -----------------------------------------------------------------


def test_report_with_the_arbiter(config):
    add(config, titled_sections(), "visions")
    corpus = {"visions": ExpectedBook(chapters=3, first="THE WATCHERS", last="THE VISIONS", group="hard")}
    [without] = evaluate(config, corpus)
    assert (without.found, without.arbiter) == (0, None)

    llm = FakeLLM(lambda step, user, out: answer())
    [result] = evaluate(config, corpus, arbiter=True, llm=llm)
    assert result.passed and (result.source, result.arbiter) == ("arbiter", "replaced")
    assert (config.run_dir(ARBITER_RUN_ID) / "visions.json").is_file()


def test_seg_report_asks_before_paid_calls(tmp_path):
    books = tmp_path / "books"
    books.mkdir()
    (books / "visions.txt").write_text(titled_sections(), encoding="utf-8")
    cfg = Path(write_config(tmp_path))
    cfg.write_text(cfg.read_text(encoding="utf-8").replace('books_dir = "data/books"', f'books_dir = "{books.as_posix()}"'))
    corpus = tmp_path / "expected.toml"
    corpus.write_text('[visions]\nchapters = 3\nfirst = "THE WATCHERS"\nlast = "THE VISIONS"\ngroup = "hard"\n')

    result = CliRunner().invoke(app, ["seg-report", "--arbiter", "--expected", str(corpus), "--config", str(cfg)], input="n\n")
    assert result.exit_code == 1
    assert "1 doubtful book(s) (visions): at most 1 paid call(s) to claude-haiku-5-5" in result.output
