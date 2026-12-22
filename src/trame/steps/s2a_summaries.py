"""Step 2a: one short summary per chapter (map step of the map-reduce analysis)."""

from __future__ import annotations

from pathlib import Path

from trame.llm import make_llm_client
from trame.pipeline import RunContext, Step, write_text_atomic
from trame.prompts import load_prompt
from trame.schemas import ChapterSummary, ChapterSummaryOutput
from trame.steps import s1_segment

NAME = "summaries"
SUMMARIES_DIR = "summaries"


def summary_path(ctx: RunContext, number: int) -> Path:
    return ctx.run_dir / SUMMARIES_DIR / f"summary_{number:02d}.json"


def load_summary(ctx: RunContext, number: int) -> ChapterSummary:
    return ChapterSummary.model_validate_json(summary_path(ctx, number).read_text(encoding="utf-8"))


def outputs(ctx: RunContext) -> list[Path]:
    index = s1_segment.load_index(ctx)
    return [summary_path(ctx, c.number) for c in index.chapters if ctx.wants_chapter(c.number)]


def run(ctx: RunContext, llm=None) -> None:
    index = s1_segment.load_index(ctx)
    prompt = load_prompt(ctx.config.paths.prompts_dir, NAME)
    llm = llm or make_llm_client(ctx.config, ctx.costs)
    for chapter in index.chapters:
        path = summary_path(ctx, chapter.number)
        if not ctx.wants_chapter(chapter.number) or not ctx.needs(path):
            continue
        system, user = prompt.render(
            book_title=index.title or "(unknown)",
            book_author=index.author or "(unknown)",
            chapter_number=chapter.number,
            chapter_count=len(index.chapters),
            chapter_heading=chapter.heading,
            chapter_text=(ctx.run_dir / chapter.file).read_text(encoding="utf-8"),
        )
        out = llm.complete(step=NAME, system=system, user=user, output_type=ChapterSummaryOutput)
        saved = ChapterSummary(chapter=chapter.number, **out.model_dump())
        write_text_atomic(path, saved.model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=outputs, run=run)
