"""Step 4c: the melodies of the score, composed once for the whole book.

Claude composes a main theme and a few motifs, each standing for something
significant in the story (a character, a group, a place, an object, an idea),
says in which chapters they are heard, and gives a direction for each of them.
Step 4d then rewrites the melodies chapter by chapter.

`trame themes` runs both steps on their own, for any book.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

from trame.config import ThemesConfig
from trame.llm import make_llm_client
from trame.llm.base import complete_checked
from trame.pipeline import PipelineError, RunContext, Step, write_text_atomic
from trame.prompts import load_prompt, load_text
from trame.schemas import MAIN_THEME, BookAnalysis, Melody, MusicBible, Themes, ThemesOutput, themes_output_for
from trame.steps import s1_segment, s2a_summaries, s2b_book_analysis, s3_chapter_analysis, s4a_music_bible
from trame.themes import fill_bars, identity, melody_problems, opening_likeness
from trame.tracks import uses_themes

NAME = "themes"
OUTPUT_FILE = "themes.json"
_SHORTEST_NOTE = 0.5  # beats
_MAX_SPAN = 11  # scale steps: an octave and a fifth
_MAX_ONE_CHAPTER_MOTIFS = 2  # a motif is made to come back
_MAX_LIKENESS = 0.75  # between two melodies of a book; unrelated melodies score about 0.3 (see themes.identity)


def output_path(ctx: RunContext) -> Path:
    return ctx.run_dir / OUTPUT_FILE


def load_themes(ctx: RunContext) -> Themes:
    path = output_path(ctx)
    if not path.is_file():
        raise PipelineError(f"No themes at {path}: run the '{NAME}' step first")
    return Themes.model_validate_json(path.read_text(encoding="utf-8"))


def themes_problems(
    out: ThemesOutput,
    *,
    book: BookAnalysis,
    bible: MusicBible,
    present: dict[int, set[str]],
    settings: ThemesConfig,
    beats_per_bar: int,
) -> list[str]:
    """What the schema cannot express. `present`: ids of the characters of each chapter."""

    def check(name: str, melody: Melody, min_bars: int, max_bars: int) -> list[str]:
        return melody_problems(
            name,
            melody.notes,
            melody.chords,
            min_bars=min_bars,
            max_bars=max_bars,
            beats_per_bar=beats_per_bar,
            shortest=_SHORTEST_NOTE,
            max_span=_MAX_SPAN,
        )

    problems = check("main theme", out.main_theme.melody, settings.main_theme_bars, settings.main_theme_bars)
    if len(out.motifs) > settings.max_motifs:
        problems.append(f"{len(out.motifs)} motifs; at most {settings.max_motifs}")

    known = {c.id for c in book.characters}
    instruments = {m.subject: m.instrument for m in bible.motifs}
    for m in out.motifs:
        problems += check(f"motif {m.id}", m.melody, settings.motif_min_bars, settings.motif_max_bars)
        if m.kind == "character":
            if m.id not in known:
                problems.append(f"motif {m.id}: a character motif takes its id from the book analysis")
            elif instruments.get(m.id, m.instrument) != m.instrument:
                problems.append(f"motif {m.id}: the bible gives this character the {instruments[m.id]}")

    chapters = [e.chapter for e in out.chapters]
    if chapters != sorted(present):
        problems.append(f"chapters must have exactly one entry per chapter {sorted(present)}, in order; got {chapters}")
    kinds = {m.id: m.kind for m in out.motifs}
    for entry in out.chapters:
        used = [u.melody for u in entry.uses]
        if len(set(used)) != len(used):
            problems.append(f"chapter {entry.chapter}: a melody is listed twice")
        for melody_id in used:
            if melody_id != MAIN_THEME and melody_id not in kinds:
                problems.append(f"chapter {entry.chapter}: unknown melody '{melody_id}'")
            elif kinds.get(melody_id) == "character" and melody_id not in present.get(entry.chapter, set()):
                problems.append(f"chapter {entry.chapter}: {melody_id} is not present in this chapter")
    heard = {u.melody for e in out.chapters for u in e.uses}
    unused = [m.id for m in out.motifs if m.id not in heard]
    if unused:
        problems.append(f"motifs never heard in any chapter: {', '.join(unused)}")
    return problems


def fix_lengths(out: ThemesOutput, beats_per_bar: int) -> ThemesOutput:
    for melody in (out.main_theme.melody, *(m.melody for m in out.motifs)):
        melody.notes, melody.chords = fill_bars(melody.notes, melody.chords, beats_per_bar)
    return out


def weaknesses(out: ThemesOutput) -> list[str]:
    """What makes usable themes poor: worth a second try, not worth losing the answer."""
    found = []
    if len(out.motifs) >= 3 and all(m.kind == "character" for m in out.motifs):
        found.append("every motif is a character; at least one must be a group, a place, an object or an idea")
    once = [m.id for m in out.motifs if sum(any(u.melody == m.id for u in e.uses) for e in out.chapters) == 1]
    if len(once) > _MAX_ONE_CHAPTER_MOTIFS:
        found.append(
            f"{len(once)} motifs are heard in one chapter only ({', '.join(once)}); at most {_MAX_ONE_CHAPTER_MOTIFS}: "
            "replace the others with elements that come back"
        )
    advice = "give one of them another contour and another rhythmic cell"
    for m in out.motifs:
        likeness = opening_likeness(out.main_theme.melody.notes, m.melody.notes)
        if likeness >= _MAX_LIKENESS:
            found.append(f"{m.id} opens like the main theme ({likeness:.0%} of the contour and rhythm match); {advice}")
    for a, b in combinations(out.motifs, 2):
        likeness = identity(a.melody.notes, b.melody.notes).whole
        if likeness >= _MAX_LIKENESS:
            found.append(f"{a.id} and {b.id} sound alike ({likeness:.0%} of the contour and rhythm match); {advice}")
    return found


def chapter_brief(ctx: RunContext, bible: MusicBible, number: int, heading: str) -> str:
    """What the composer reads about one chapter: what happens, where, who, and its place in the score."""
    summary = s2a_summaries.load_summary(ctx, number)
    analysis = s3_chapter_analysis.load_chapter_analysis(ctx, number)
    arc = bible.arc_for(number)
    present = ", ".join(f"{c.id} ({c.importance:g})" for c in analysis.characters_present) or "none"
    return "\n".join(
        [
            f"## Chapter {number}: {heading}",
            f"Summary: {summary.summary}",
            f"Places: {'; '.join(summary.settings)}",
            f"Characters present (importance): {present}",
            f"Mood: {', '.join(analysis.surface_mood)}. Undertone: {analysis.narrative_undertone}",
            f"Role in the book: {analysis.arc_role}",
            f"Score: {arc.key}, valence {arc.valence:g}, arousal {arc.arousal:g}. {arc.dramatic_function}",
        ]
    )


def build_prompt(ctx: RunContext) -> tuple[str, str]:
    """The system and user prompts. Raises PipelineError if an earlier step is missing."""
    index = s1_segment.load_index(ctx)
    missing = [
        c.number
        for c in index.chapters
        if not s2a_summaries.summary_path(ctx, c.number).is_file()
        or not s3_chapter_analysis.analysis_path(ctx, c.number).is_file()
    ]
    if missing:
        raise PipelineError(
            f"Step '{NAME}' needs every chapter summary and analysis; missing: {', '.join(map(str, missing))}"
        )
    book = s2b_book_analysis.load_book_analysis(ctx)
    bible = s4a_music_bible.load_music_bible(ctx)
    try:
        chapters = "\n\n".join(chapter_brief(ctx, bible, c.number, c.heading) for c in index.chapters)
    except KeyError as e:
        raise PipelineError(f"The music bible does not cover every chapter: {e}") from e
    settings = ctx.config.themes
    return load_prompt(ctx.config.paths.prompts_dir, NAME).render(
        book_analysis=book.model_dump_json(indent=2),
        music_bible=bible.model_dump_json(indent=2, exclude={"score_arc", "exclusions", "production"}),
        chapters=chapters,
        chapter_count=len(index.chapters),
        beats_per_bar=ctx.config.loop.beats_per_bar,
        main_theme_bars=settings.main_theme_bars,
        motif_min_bars=settings.motif_min_bars,
        motif_max_bars=settings.motif_max_bars,
        max_motifs=settings.max_motifs,
        max_one_chapter_motifs=_MAX_ONE_CHAPTER_MOTIFS,
    )


def compose(ctx: RunContext, llm=None) -> Themes:
    """One paid call, or two if the first answer breaks a rule. Saves themes.json."""
    system, user = build_prompt(ctx)
    book = s2b_book_analysis.load_book_analysis(ctx)
    bible = s4a_music_bible.load_music_bible(ctx)
    present = {
        c.number: {p.id for p in s3_chapter_analysis.load_chapter_analysis(ctx, c.number).characters_present}
        for c in s1_segment.load_index(ctx).chapters
    }
    out = complete_checked(
        llm or make_llm_client(ctx.config, ctx.costs),
        step=NAME,
        system=system,
        user=user,
        output_type=themes_output_for(bible.palette),
        check=lambda o: themes_problems(
            o,
            book=book,
            bible=bible,
            present=present,
            settings=ctx.config.themes,
            beats_per_bar=ctx.config.loop.beats_per_bar,
        ),
        fix_template=load_text(ctx.config.paths.prompts_dir, s4a_music_bible.FIX_TEMPLATE),
        weaknesses=weaknesses,
        repair=lambda o: fix_lengths(o, ctx.config.loop.beats_per_bar),
    )
    themes = Themes(**out.model_dump())
    write_text_atomic(output_path(ctx), themes.model_dump_json(indent=2))
    return themes


STEP = Step(name=NAME, outputs=lambda ctx: [output_path(ctx)], run=compose, enabled=uses_themes)
