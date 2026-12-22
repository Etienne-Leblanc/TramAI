"""Step 4a: the music bible, the composer's concept for the whole score."""

from __future__ import annotations

from pathlib import Path

from trame.llm import make_llm_client
from trame.llm.base import complete_checked
from trame.music_prompt import banned_terms, find_problems
from trame.pipeline import PipelineError, RunContext, Step, write_text_atomic
from trame.prompts import load_prompt, load_text
from trame.schemas import MusicBible, MusicBibleOutput, music_bible_output_for
from trame.steps import s1_segment, s2b_book_analysis, s3_chapter_analysis

NAME = "music_bible"
OUTPUT_FILE = "music_bible.json"
FIX_TEMPLATE = "fix_output"


def output_path(ctx: RunContext) -> Path:
    return ctx.run_dir / OUTPUT_FILE


def load_music_bible(ctx: RunContext) -> MusicBible:
    path = output_path(ctx)
    if not path.is_file():
        raise PipelineError(f"No music bible at {path}: run the '{NAME}' step first")
    return MusicBible.model_validate_json(path.read_text(encoding="utf-8"))


def bible_problems(bible: MusicBibleOutput, chapters: list[int], banned: list[str]) -> list[str]:
    problems = []
    arc = [e.chapter for e in bible.score_arc]
    if arc != chapters:
        problems.append(f"score_arc must have exactly one entry per chapter {chapters}, in order; got {arc}")
    banned = banned + bible.exclusions
    problems += find_problems("style", bible.style, banned)
    problems += find_problems("production", bible.production, banned)
    return problems


def run(ctx: RunContext) -> None:
    index = s1_segment.load_index(ctx)
    # The bible plans the whole score at once: every chapter analysis is required.
    missing = [c.number for c in index.chapters if not s3_chapter_analysis.analysis_path(ctx, c.number).is_file()]
    if missing:
        raise PipelineError(
            f"Step '{NAME}' needs every chapter analysis; missing: {', '.join(map(str, missing))}. "
            f"Run the '{s3_chapter_analysis.NAME}' step on all chapters first."
        )
    book = s2b_book_analysis.load_book_analysis(ctx)
    analyses = "\n\n".join(
        f"## Chapter {c.number}: {c.heading}\n"
        + s3_chapter_analysis.load_chapter_analysis(ctx, c.number).model_dump_json(
            indent=2, exclude={"chapter", "chapter_count"}
        )
        for c in index.chapters
    )
    bounds = ctx.config.music_plan
    output_type = music_bible_output_for(
        [c.id for c in book.characters],
        tempo_min=bounds.tempo_min_bpm,
        tempo_max=bounds.tempo_max_bpm,
        arousal_ceiling=bounds.arousal_ceiling,
    )
    prompt = load_prompt(ctx.config.paths.prompts_dir, NAME)
    system, user = prompt.render(
        book_analysis=book.model_dump_json(indent=2),
        chapter_count=len(index.chapters),
        chapter_analyses=analyses,
        tempo_min=bounds.tempo_min_bpm,
        tempo_max=bounds.tempo_max_bpm,
        arousal_ceiling=bounds.arousal_ceiling,
    )
    chapters = [c.number for c in index.chapters]
    banned = banned_terms(book)
    bible = complete_checked(
        make_llm_client(ctx.config, ctx.costs),
        step=NAME,
        system=system,
        user=user,
        output_type=output_type,
        check=lambda out: bible_problems(out, chapters, banned),
        fix_template=load_text(ctx.config.paths.prompts_dir, FIX_TEMPLATE),
    )
    write_text_atomic(output_path(ctx), MusicBible(**bible.model_dump()).model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=lambda ctx: [output_path(ctx)], run=run)
