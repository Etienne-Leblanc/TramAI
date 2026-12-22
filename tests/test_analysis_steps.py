import json

import pytest
from pydantic import ValidationError

from trame.pipeline import PipelineError, RunContext, StepStatus, run_step
from trame.schemas import BookAnalysis, ChapterSummaryOutput
from trame.steps import s1_segment, s2a_summaries, s2b_book_analysis
from tests.fakes import FakeLLM

REPO_PROMPTS = __import__("pathlib").Path(__file__).resolve().parents[1] / "prompts"


@pytest.fixture
def ctx_factory(config, monkeypatch):
    """A book of 3 chapters, segmented, with the repo prompts."""
    paths = config.paths.model_copy(update={"prompts_dir": REPO_PROMPTS})
    cfg = config.model_copy(update={"paths": paths})
    book = cfg.book_path("book")
    book.parent.mkdir(parents=True)
    header = "Title: Test Book\nAuthor: Jane Doe\n*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n"
    body = "".join(f"CHAPTER {n}\n\n" + "\n".join([f"text{n} " * 10] * 25) + "\n\n" for n in range(1, 4))
    book.write_text(header + body, encoding="utf-8")
    run_step(s1_segment.STEP, RunContext(book_id="book", config=cfg))
    return lambda **kw: RunContext(book_id="book", config=cfg, **kw)


def summary_for(step, user, output_type):
    assert output_type is ChapterSummaryOutput
    n = next(w for w in user.split() if w.startswith("text"))[4:]
    return ChapterSummaryOutput(summary=f"Summary {n}.", key_events=[f"Event {n}"], characters=["Scrooge"], settings=["London"])


ANALYSIS = BookAnalysis(
    title="Test Book", author="Jane Doe", genre="fable", era="London, 1840s", settings=["London"],
    tone="dark, warm", global_arc="A miser changes.",
    characters=[{"id": "ebenezer_scrooge", "name": "Ebenezer Scrooge", "aliases": ["Scrooge"],
                 "role": "protagonist", "description": "A miser."}],
)


def test_summaries_per_chapter_and_cache(ctx_factory, monkeypatch):
    llm = FakeLLM(summary_for)
    monkeypatch.setattr(s2a_summaries, "make_llm_client", lambda cfg, costs: llm)

    assert run_step(s2a_summaries.STEP, ctx_factory(chapters=[1, 3])) is StepStatus.RAN
    assert len(llm.calls) == 2
    ctx = ctx_factory()
    assert s2a_summaries.load_summary(ctx, 3).summary == "Summary 3."
    step, system, user = llm.calls[0]
    assert step == "summaries"
    assert "Book: Test Book, by Jane Doe" in user and "Chapter 1 of 3: CHAPTER 1" in user
    assert "<chapter_text>\ntext1" in user

    # Only the missing chapter is paid for.
    assert run_step(s2a_summaries.STEP, ctx) is StepStatus.RAN
    assert len(llm.calls) == 3
    assert run_step(s2a_summaries.STEP, ctx) is StepStatus.SKIPPED
    assert len(llm.calls) == 3


def test_book_analysis_needs_every_summary(ctx_factory, monkeypatch):
    monkeypatch.setattr(s2a_summaries, "make_llm_client", lambda cfg, costs: FakeLLM(summary_for))
    run_step(s2a_summaries.STEP, ctx_factory(chapters=[1]))
    llm = FakeLLM(lambda *a: ANALYSIS)
    monkeypatch.setattr(s2b_book_analysis, "make_llm_client", lambda cfg, costs: llm)
    with pytest.raises(PipelineError, match="missing: 2, 3"):
        run_step(s2b_book_analysis.STEP, ctx_factory())
    assert llm.calls == []


def test_book_analysis_from_summaries(ctx_factory, monkeypatch):
    monkeypatch.setattr(s2a_summaries, "make_llm_client", lambda cfg, costs: FakeLLM(summary_for))
    ctx = ctx_factory()
    run_step(s2a_summaries.STEP, ctx)
    llm = FakeLLM(lambda *a: ANALYSIS)
    monkeypatch.setattr(s2b_book_analysis, "make_llm_client", lambda cfg, costs: llm)

    assert run_step(s2b_book_analysis.STEP, ctx) is StepStatus.RAN
    assert s2b_book_analysis.load_book_analysis(ctx) == ANALYSIS
    _, _, user = llm.calls[0]
    assert "(3 chapters)" in user
    assert "## Chapter 2: CHAPTER 2\nSummary 2." in user
    assert "synopsis" not in user.lower()
    assert run_step(s2b_book_analysis.STEP, ctx) is StepStatus.SKIPPED


def test_index_has_metadata(ctx_factory):
    index = s1_segment.load_index(ctx_factory())
    assert (index.title, index.author) == ("Test Book", "Jane Doe")


@pytest.mark.parametrize(
    "characters",
    [
        [{"id": "Scrooge", "name": "S", "aliases": [], "role": "r", "description": "d"}],
        [{"id": "a", "name": "A", "aliases": [], "role": "r", "description": "d"},
         {"id": "a", "name": "B", "aliases": [], "role": "r", "description": "d"}],
    ],
)
def test_book_analysis_rejects_bad_ids(characters):
    data = json.loads(ANALYSIS.model_dump_json())
    data["characters"] = characters
    with pytest.raises(ValidationError):
        BookAnalysis.model_validate(data)


# --- Step 3 -----------------------------------------------------------------

from trame.steps import s3_chapter_analysis  # noqa: E402
from trame.schemas import chapter_analysis_output_for  # noqa: E402


def analysis_for(step, user, output_type):
    n = user.split("Chapter ")[-1].split(" of ")[0]
    return output_type.model_validate({
        "arc_role": f"role {n}", "link_to_previous": "none", "surface_mood": ["eerie"],
        "narrative_undertone": "u", "tension": 0.5, "intra_chapter_arc": "a", "setting": "s",
        "narrative_pace": "p", "characters_present": [{"id": "ebenezer_scrooge", "importance": 1.0}],
    })


@pytest.fixture
def analysed(ctx_factory, monkeypatch):
    """Summaries and book analysis done; returns the FakeLLM used by step 3."""
    monkeypatch.setattr(s2a_summaries, "make_llm_client", lambda cfg, costs: FakeLLM(summary_for))
    monkeypatch.setattr(s2b_book_analysis, "make_llm_client", lambda cfg, costs: FakeLLM(lambda *a: ANALYSIS))
    ctx = ctx_factory()
    run_step(s2a_summaries.STEP, ctx)
    run_step(s2b_book_analysis.STEP, ctx)
    llm = FakeLLM(analysis_for)
    monkeypatch.setattr(s3_chapter_analysis, "make_llm_client", lambda cfg, costs: llm)
    return llm


def test_character_ids_are_an_enum():
    output_type = chapter_analysis_output_for(["ebenezer_scrooge"])
    data = analysis_for("x", "Chapter 1 of 3", output_type).model_dump()
    data["characters_present"] = [{"id": "nobody", "importance": 0.5}]
    with pytest.raises(ValidationError):
        output_type.model_validate(data)


def test_chapter_analysis_per_chapter(ctx_factory, analysed):
    ctx = ctx_factory(chapters=[2])
    assert run_step(s3_chapter_analysis.STEP, ctx) is StepStatus.RAN
    step, system, user = analysed.calls[0]
    assert step == "chapter_analysis"
    assert '"id": "ebenezer_scrooge"' in user  # book analysis
    assert "## Chapter 1: CHAPTER 1\nSummary 1." in user  # previous summaries only
    assert "Summary 2." not in user and "Summary 3." not in user
    assert "Chapter 2 of 3: CHAPTER 2" in user and "<chapter_text>\ntext2" in user

    saved = s3_chapter_analysis.load_chapter_analysis(ctx, 2)
    assert (saved.chapter, saved.chapter_count, saved.arc_role) == (2, 3, "role 2")

    full = ctx_factory()
    run_step(s3_chapter_analysis.STEP, full)
    assert len(analysed.calls) == 3  # chapters 1 and 3 only
    assert "(this is the first chapter)" in analysed.calls[1][2]
    assert run_step(s3_chapter_analysis.STEP, full) is StepStatus.SKIPPED


def test_chapter_analysis_needs_previous_summaries(ctx_factory, analysed):
    ctx = ctx_factory()
    s2a_summaries.summary_path(ctx, 1).unlink()
    with pytest.raises(PipelineError, match="missing: 1"):
        run_step(s3_chapter_analysis.STEP, ctx_factory(chapters=[3]))
    assert analysed.calls == []


def test_chapter_analysis_needs_book_analysis(ctx_factory, analysed):
    ctx = ctx_factory()
    s2b_book_analysis.output_path(ctx).unlink()
    with pytest.raises(PipelineError, match="No book analysis"):
        run_step(s3_chapter_analysis.STEP, ctx)
