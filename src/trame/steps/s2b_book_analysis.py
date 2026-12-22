"""Step 2b: analysis of the whole book from the chapter summaries (reduce step)."""

from __future__ import annotations

from pathlib import Path

from trame.llm import make_llm_client
from trame.pipeline import PipelineError, RunContext, Step, write_text_atomic
from trame.prompts import load_prompt
from trame.schemas import BookAnalysis, ChapterSummary
from trame.steps import s1_segment, s2a_summaries

NAME = "book_analysis"
OUTPUT_FILE = "book_analysis.json"


def output_path(ctx: RunContext) -> Path:
    return ctx.run_dir / OUTPUT_FILE


def load_book_analysis(ctx: RunContext) -> BookAnalysis:
    path = output_path(ctx)
    if not path.is_file():
        raise PipelineError(f"No book analysis at {path}: run the '{NAME}' step first")
    return BookAnalysis.model_validate_json(path.read_text(encoding="utf-8"))


def format_summary(s: ChapterSummary, heading: str) -> str:
    events = "\n".join(f"  - {e}" for e in s.key_events)
    return (
        f"## Chapter {s.chapter}: {heading}\n"
        f"{s.summary}\n"
        f"Key events:\n{events}\n"
        f"Characters: {', '.join(s.characters) or '-'}\n"
        f"Settings: {', '.join(s.settings) or '-'}"
    )


def run(ctx: RunContext, llm=None) -> None:
    index = s1_segment.load_index(ctx)
    # The whole book is analysed at once: every summary is required, whatever --chapters says.
    missing = [c.number for c in index.chapters if not s2a_summaries.summary_path(ctx, c.number).is_file()]
    if missing:
        raise PipelineError(
            f"Step '{NAME}' needs every chapter summary; missing: {', '.join(map(str, missing))}. "
            f"Run the '{s2a_summaries.NAME}' step on all chapters first."
        )
    summaries = "\n\n".join(
        format_summary(s2a_summaries.load_summary(ctx, c.number), c.heading) for c in index.chapters
    )

    prompt = load_prompt(ctx.config.paths.prompts_dir, NAME)
    system, user = prompt.render(
        book_title=index.title or "(unknown)",
        book_author=index.author or "(unknown)",
        chapter_count=len(index.chapters),
        summaries=summaries,
    )
    llm = llm or make_llm_client(ctx.config, ctx.costs)
    analysis = llm.complete(step=NAME, system=system, user=user, output_type=BookAnalysis)
    write_text_atomic(output_path(ctx), analysis.model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=lambda ctx: [output_path(ctx)], run=run)
