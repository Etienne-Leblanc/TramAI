"""Step 3: detailed analysis of each chapter, in the context of the whole book."""

from __future__ import annotations

from pathlib import Path

from trame.llm import make_llm_client
from trame.pipeline import PipelineError, RunContext, Step, write_text_atomic
from trame.prompts import load_prompt
from trame.schemas import ChapterAnalysis, chapter_analysis_output_for
from trame.steps import s1_segment, s2a_summaries, s2b_book_analysis

NAME = "chapter_analysis"
ANALYSIS_DIR = "chapter_analysis"
FIRST_CHAPTER = "(this is the first chapter)"


def analysis_path(ctx: RunContext, number: int) -> Path:
    return ctx.run_dir / ANALYSIS_DIR / f"chapter_analysis_{number:02d}.json"


def load_chapter_analysis(ctx: RunContext, number: int) -> ChapterAnalysis:
    path = analysis_path(ctx, number)
    if not path.is_file():
        raise PipelineError(f"No analysis for chapter {number} at {path}: run the '{NAME}' step first")
    return ChapterAnalysis.model_validate_json(path.read_text(encoding="utf-8"))


def outputs(ctx: RunContext) -> list[Path]:
    index = s1_segment.load_index(ctx)
    return [analysis_path(ctx, c.number) for c in index.chapters if ctx.wants_chapter(c.number)]


def run(ctx: RunContext) -> None:
    index = s1_segment.load_index(ctx)
    todo = [
        c for c in index.chapters if ctx.wants_chapter(c.number) and ctx.needs(analysis_path(ctx, c.number))
    ]
    if not todo:
        return

    book = s2b_book_analysis.load_book_analysis(ctx)
    # Chapter n needs the summaries of chapters 1 to n-1.
    needed = range(1, max(c.number for c in todo))
    missing = [n for n in needed if not s2a_summaries.summary_path(ctx, n).is_file()]
    if missing:
        raise PipelineError(
            f"Step '{NAME}' needs the summaries of the previous chapters; missing: {', '.join(map(str, missing))}"
        )
    summaries = {n: s2a_summaries.load_summary(ctx, n) for n in needed}
    output_type = chapter_analysis_output_for([c.id for c in book.characters])
    prompt = load_prompt(ctx.config.paths.prompts_dir, NAME)
    llm = make_llm_client(ctx.config, ctx.costs)

    for chapter in todo:
        previous = "\n\n".join(
            s2b_book_analysis.format_summary(summaries[n], index.get(n).heading) for n in range(1, chapter.number)
        )
        system, user = prompt.render(
            book_analysis=book.model_dump_json(indent=2),
            chapter_number=chapter.number,
            chapter_count=len(index.chapters),
            chapter_heading=chapter.heading,
            previous_summaries=previous or FIRST_CHAPTER,
            chapter_text=(ctx.run_dir / chapter.file).read_text(encoding="utf-8"),
        )
        out = llm.complete(step=NAME, system=system, user=user, output_type=output_type)
        saved = ChapterAnalysis(chapter=chapter.number, chapter_count=len(index.chapters), **out.model_dump())
        write_text_atomic(analysis_path(ctx, chapter.number), saved.model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=outputs, run=run)
