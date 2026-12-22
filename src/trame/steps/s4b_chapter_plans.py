"""Step 4b: one musical plan per chapter, with the text-to-audio prompt assembled by code."""

from __future__ import annotations

from pathlib import Path

from trame.llm import make_llm_client
from trame.llm.base import complete_checked
from trame.music_prompt import assemble, banned_terms, negative_prompt, plan_problems, word_count
from trame.pipeline import PipelineError, RunContext, Step, write_text_atomic
from trame.prompts import load_prompt, load_text
from trame.schemas import ChapterPlan, ChapterPlanOutput, MusicBible, chapter_plan_output_for
from trame.steps import s1_segment, s2b_book_analysis, s3_chapter_analysis, s4a_music_bible

NAME = "chapter_plans"
PLAN_DIR = "chapter_plans"
MUSIC_TEMPLATE = "music_prompt"
FIRST_CHAPTER = "(this is the first chapter)"


def plan_path(ctx: RunContext, number: int) -> Path:
    return ctx.run_dir / PLAN_DIR / f"chapter_plan_{number:02d}.json"


def load_chapter_plan(ctx: RunContext, number: int) -> ChapterPlan:
    path = plan_path(ctx, number)
    if not path.is_file():
        raise PipelineError(f"No plan for chapter {number} at {path}: run the '{NAME}' step first")
    return ChapterPlan.model_validate_json(path.read_text(encoding="utf-8"))


def outputs(ctx: RunContext) -> list[Path]:
    index = s1_segment.load_index(ctx)
    return [plan_path(ctx, c.number) for c in index.chapters if ctx.wants_chapter(c.number)]


def check_plan(
    plan: ChapterPlanOutput, bible: MusicBible, template: str, banned: list[str], max_words: int
) -> list[str]:
    problems = plan_problems(plan, banned + bible.exclusions + plan.chapter_exclusions)
    words = word_count(assemble(template, bible, plan))
    if words > max_words:
        problems.append(f"the assembled prompt has {words} words; shorten the phrases to stay under {max_words}")
    return problems


def run(ctx: RunContext) -> None:
    index = s1_segment.load_index(ctx)
    todo = [c for c in index.chapters if ctx.wants_chapter(c.number) and ctx.needs(plan_path(ctx, c.number))]
    if not todo:
        return

    # Each plan continues the previous one: chapter n needs plan n-1, already
    # saved or planned earlier in this run. Checked before paying for anything.
    planned = {c.number for c in todo}
    missing = [
        c.number - 1
        for c in todo
        if c.number > 1 and c.number - 1 not in planned and not plan_path(ctx, c.number - 1).is_file()
    ]
    if missing:
        raise PipelineError(
            f"Step '{NAME}' plans chapters in order; missing previous plans: {', '.join(map(str, missing))}"
        )
    no_analysis = [c.number for c in todo if not s3_chapter_analysis.analysis_path(ctx, c.number).is_file()]
    if no_analysis:
        raise PipelineError(f"Step '{NAME}' needs the chapter analyses; missing: {', '.join(map(str, no_analysis))}")

    bible = s4a_music_bible.load_music_bible(ctx)
    book = s2b_book_analysis.load_book_analysis(ctx)
    settings = ctx.config.music_plan
    prompts_dir = ctx.config.paths.prompts_dir
    prompt = load_prompt(prompts_dir, NAME)
    template = load_text(prompts_dir, MUSIC_TEMPLATE)
    fix_template = load_text(prompts_dir, s4a_music_bible.FIX_TEMPLATE)
    character_ids = [c.id for c in book.characters]
    output_type = chapter_plan_output_for(
        bible, character_ids=character_ids, arousal_ceiling=settings.arousal_ceiling
    )
    banned = banned_terms(book)
    characters = "\n".join(f"- {c.id}: {c.name} ({c.role})" for c in book.characters)
    llm = make_llm_client(ctx.config, ctx.costs)

    for chapter in todo:
        try:
            arc = bible.arc_for(chapter.number)
        except KeyError as e:
            raise PipelineError(f"The music bible has no score_arc entry for chapter {chapter.number}") from e
        previous = (
            load_chapter_plan(ctx, chapter.number - 1).model_dump_json(indent=2) if chapter.number > 1 else FIRST_CHAPTER
        )
        analysis = s3_chapter_analysis.load_chapter_analysis(ctx, chapter.number)
        system, user = prompt.render(
            music_bible=bible.model_dump_json(indent=2, exclude={"score_arc"}),
            characters=characters,
            chapter_number=chapter.number,
            chapter_count=len(index.chapters),
            chapter_heading=chapter.heading,
            arc_entry=arc.model_dump_json(indent=2),
            chapter_analysis=analysis.model_dump_json(indent=2, exclude={"chapter", "chapter_count"}),
            previous_plan=previous,
        )
        plan = complete_checked(
            llm,
            step=NAME,
            system=system,
            user=user,
            output_type=output_type,
            check=lambda out: check_plan(out, bible, template, banned, settings.max_prompt_words),
            fix_template=fix_template,
        )
        saved = ChapterPlan(
            chapter=chapter.number,
            prompt=assemble(template, bible, plan),
            negative_prompt=negative_prompt(settings.base_negative_prompt, bible.exclusions, plan.chapter_exclusions),
            **plan.model_dump(),
        )
        write_text_atomic(plan_path(ctx, chapter.number), saved.model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=outputs, run=run)
