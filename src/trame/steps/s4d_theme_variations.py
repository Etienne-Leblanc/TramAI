"""Step 4d: the melodies rewritten for each chapter.

A theme that comes back is not replayed in another key: it is transformed, as
film composers do. For each chapter, Claude rewrites the notes, the harmony,
the rhythm, the style and the accompaniment of its melodies to show the state
of what they stand for. The code checks that each melody is still recognisable.

Like step 4c, run by `trame themes` only for now.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from trame.config import ThemesConfig
from trame.costs import llm_cost
from trame.llm import make_llm_client
from trame.llm.base import complete_checked
from trame.pipeline import PipelineError, RunContext, Step, write_text_atomic
from trame.prompts import load_prompt, load_text
from trame.schemas import (
    ChapterThemes,
    ChapterVariations,
    ChapterVariationsOutput,
    Melody,
    MusicBible,
    Themes,
    ThemeVariation,
    chapter_variations_output_for,
)
from trame.steps import s1_segment, s4a_music_bible, s4b_chapter_plans, s4c_themes
from trame.themes import Identity, fill_bars, identity, melody_problems
from trame.tracks import uses_themes

NAME = "theme_variations"
VARIATION_DIR = "theme_variations"
GUIDE_DIR = "theme_guides"  # written by step 4e
FIRST_HEARING = "(first hearing in the book)"

_SHORTEST_NOTE = 0.25  # beats: ornaments may be fast
_MAX_SPAN = 14  # scale steps: two octaves
# Below these scores, the ear loses the melody (see themes.identity).
_MIN_WHOLE = 0.5
_MIN_HEAD = 0.85  # enough for a variation that only quotes the opening
_QUOTING = {"fragmentation", "sequence", "truncation", "extension"}


def variation_path(ctx: RunContext, number: int) -> Path:
    return ctx.run_dir / VARIATION_DIR / f"variation_{number:02d}.json"


def load_variations(ctx: RunContext, number: int) -> ChapterVariations:
    path = variation_path(ctx, number)
    if not path.is_file():
        raise PipelineError(f"No theme variations for chapter {number} at {path}: run the '{NAME}' step first")
    return ChapterVariations.model_validate_json(path.read_text(encoding="utf-8"))


def is_missing(ctx: RunContext, number: int) -> bool:
    """True if the chapter has no variations, or only those of themes composed again since."""
    path, themes = variation_path(ctx, number), s4c_themes.output_path(ctx)
    return ctx.needs(path) or (themes.is_file() and path.stat().st_mtime < themes.stat().st_mtime)


def outputs(ctx: RunContext) -> list[Path]:
    return [variation_path(ctx, c.number) for c in s1_segment.load_index(ctx).chapters if ctx.wants_chapter(c.number)]


def chapter_key_and_tempo(ctx: RunContext, bible: MusicBible, number: int) -> tuple[str, float]:
    """Those of the chapter's plan, which its music prompt states; those of the bible before step 4b."""
    if s4b_chapter_plans.plan_path(ctx, number).is_file():
        plan = s4b_chapter_plans.load_chapter_plan(ctx, number)
        return plan.key, plan.tempo_bpm
    return bible.arc_for(number).key, (bible.tempo_min_bpm + bible.tempo_max_bpm) / 2


def variation_identity(original: Melody, variation: ThemeVariation) -> Identity:
    return identity(original.notes, variation.notes, inverted="inversion" in variation.techniques)


def variations_problems(
    out: ChapterVariationsOutput, entry: ChapterThemes, themes: Themes, settings: ThemesConfig
) -> list[str]:
    expected = [u.melody for u in entry.uses]
    got = [v.melody for v in out.variations]
    if got != expected:
        return [f"write exactly one variation per melody, in this order: {', '.join(expected)}; got {', '.join(got)}"]
    problems = []
    for v in out.variations:
        problems += melody_problems(
            v.melody,
            v.notes,
            v.chords,
            min_bars=settings.variation_min_bars,
            max_bars=settings.variation_max_bars,
            beats_per_bar=out.beats_per_bar,
            shortest=_SHORTEST_NOTE,
            max_span=_MAX_SPAN,
        )
    return problems


def fix_lengths(out: ChapterVariationsOutput) -> ChapterVariationsOutput:
    for v in out.variations:
        v.notes, v.chords = fill_bars(v.notes, v.chords, out.beats_per_bar)
    return out


def weaknesses(out: ChapterVariationsOutput, themes: Themes) -> list[str]:
    """What makes usable variations poor: worth a second try, not worth losing the answer."""
    found = []
    for v in out.variations:
        original, _ = themes.melody(v.melody)
        kept = variation_identity(original, v)
        if kept.whole < _MIN_WHOLE and not (kept.head >= _MIN_HEAD and _QUOTING & set(v.techniques)):
            found.append(
                f"{v.melody}: no longer recognisable (likeness to the original {kept.whole:.0%}, to its opening "
                f"{kept.head:.0%}); keep its main notes in their order with ornaments between them, or quote its "
                "opening exactly"
            )
        if (v.notes, v.chords) == (original.notes, original.chords) and v.techniques != ["plain_statement"]:
            found.append(f"{v.melody}: its notes and chords are those of the original; transform them")
    return found


@dataclass(frozen=True)
class MissingCalls:
    """What `trame themes` still has to pay for, retries aside."""

    themes: bool
    chapters: int
    cost_usd: float

    @property
    def calls(self) -> int:
        return int(self.themes) + self.chapters


def missing_calls(ctx: RunContext) -> MissingCalls:
    """Raises PipelineError if an earlier step is missing, before anything is paid."""
    system, user = s4c_themes.build_prompt(ctx)
    estimate, llm = ctx.config.estimate, ctx.config.llm
    themes = ctx.needs(s4c_themes.output_path(ctx))
    numbers = [c.number for c in s1_segment.load_index(ctx).chapters]
    chapters = len(numbers) if themes else sum(is_missing(ctx, n) for n in numbers)
    cost = chapters * llm_cost(
        llm.pricing_for(llm.model_for(NAME)),
        input_tokens=estimate.theme_variations_input_tokens,
        output_tokens=estimate.theme_variations_output_tokens,
    )
    if themes:
        cost += llm_cost(
            llm.pricing_for(llm.model_for(s4c_themes.NAME)),
            input_tokens=(len(system) + len(user)) // 3,
            output_tokens=estimate.themes_output_tokens,
        )
    return MissingCalls(themes, chapters, cost)


def _history(ctx: RunContext, melody_id: str, before: int) -> str:
    """How a melody was treated in the earlier chapters, so that each return means something new."""
    lines = []
    for number in range(1, before):
        if variation_path(ctx, number).is_file():
            for v in load_variations(ctx, number).variations:
                if v.melody == melody_id:
                    lines.append(f"- Chapter {number}: {v.style} ({', '.join(v.techniques)}; {v.instrument}). {v.state}")
    return "\n".join(lines) or FIRST_HEARING


def _melody_brief(ctx: RunContext, themes: Themes, entry: ChapterThemes) -> str:
    """Each melody of the chapter: what it stands for, its original notes, its direction and its past."""
    blocks = []
    for use in entry.uses:
        melody, instrument = themes.melody(use.melody)
        source = next((m for m in themes.motifs if m.id == use.melody), None)
        subject = f"{source.name} ({source.kind}): {source.meaning}" if source else themes.main_theme.meaning
        evolution = source.evolution if source else themes.main_theme.evolution
        blocks.append(
            "\n".join(
                [
                    f"## {use.melody}",
                    f"Stands for: {subject}",
                    f"Evolution in the book: {evolution}",
                    f"Original instrument: {instrument}",
                    f"Original melody: {melody.model_dump_json()}",
                    f"Why it is here: {use.reason}",
                    f"Direction for this chapter: {use.direction}",
                    f"Earlier variations:\n{_history(ctx, use.melody, entry.chapter)}",
                ]
            )
        )
    return "\n\n".join(blocks)


def _plan_brief(ctx: RunContext, number: int) -> str:
    """What the chapter's music plan already decided, if step 4b has run."""
    if not s4b_chapter_plans.plan_path(ctx, number).is_file():
        return "(no plan yet)"
    plan = s4b_chapter_plans.load_chapter_plan(ctx, number)
    voices = "\n".join(f"- {v.instrument} ({v.role}): {v.phrase}" for v in plan.voices)
    return (
        f"Emotional state of the loop: {plan.center_of_gravity}\nMood: {', '.join(plan.mood_words)}; {plan.energy}; "
        f"{plan.texture}\nVoices:\n{voices}"
    )


def run(ctx: RunContext, llm=None) -> None:
    """One paid call per chapter, or two if an answer breaks a rule. Chapters already done are kept."""
    index = s1_segment.load_index(ctx)
    todo = [c for c in index.chapters if ctx.wants_chapter(c.number) and is_missing(ctx, c.number)]
    if not todo:
        return
    themes = s4c_themes.load_themes(ctx)
    bible = s4a_music_bible.load_music_bible(ctx)
    entries = {e.chapter: e for e in themes.chapters}
    settings = ctx.config.themes
    prompts_dir = ctx.config.paths.prompts_dir
    prompt = load_prompt(prompts_dir, NAME)
    fix_template = load_text(prompts_dir, s4a_music_bible.FIX_TEMPLATE)
    llm = llm or make_llm_client(ctx.config, ctx.costs)

    for chapter in todo:
        entry = entries[chapter.number]
        key, tempo = chapter_key_and_tempo(ctx, bible, chapter.number)
        system, user = prompt.render(
            chapter=s4c_themes.chapter_brief(ctx, bible, chapter.number, chapter.heading),
            chapter_count=len(index.chapters),
            plan=_plan_brief(ctx, chapter.number),
            key=key,
            tempo=f"{tempo:g}",
            palette=", ".join(bible.palette),
            harmonic_language=bible.harmonic_language,
            exclusions=", ".join(bible.exclusions) or "none",
            melodies=_melody_brief(ctx, themes, entry),
            min_bars=settings.variation_min_bars,
            max_bars=settings.variation_max_bars,
        )
        out = complete_checked(
            llm,
            step=NAME,
            system=system,
            user=user,
            output_type=chapter_variations_output_for(bible.palette, [u.melody for u in entry.uses]),
            check=lambda o, entry=entry: variations_problems(o, entry, themes, settings),
            fix_template=fix_template,
            weaknesses=lambda o: weaknesses(o, themes),
            repair=fix_lengths,
        )
        saved = ChapterVariations(chapter=chapter.number, key=key, tempo_bpm=tempo, **out.model_dump())
        write_text_atomic(variation_path(ctx, chapter.number), saved.model_dump_json(indent=2))
        for old in (ctx.run_dir / GUIDE_DIR).glob(f"chapter_{chapter.number:02d}[._]*"):
            old.unlink()  # it plays the previous notes; its solo takes stay


STEP = Step(name=NAME, outputs=outputs, run=run, enabled=uses_themes)
