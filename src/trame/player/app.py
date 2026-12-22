"""Gradio player (step 7): choose a book and a chapter, hear its loop, read its musical plan;
add books from Project Gutenberg or a file, and generate their soundtrack after a cost estimate.

The view logic lives in plain functions (list_chapters, chapter_view) so it can
be tested without a server; build_app only wires it into Gradio.

The loop is played by a small Web Audio player (loop_player.*) rather than
gr.Audio: it shows the whole waveform without scrolling, has no download or
share button, and loops sample-accurately, so the seam is heard as it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import quote

import gradio as gr
import numpy as np
import soundfile as sf

from trame.catalog import PAGE_SIZE, CatalogError, download_text, ebook_id_from_url, search
from trame.config import Config
from trame.estimate import estimate_cost
from trame.jobs import Jobs, percent_done, step_progress
from trame.library import BookInfo, add_book, book_info, generated_books, read_upload
from trame.pipeline import PipelineError, RunContext
from trame.schemas import MAIN_THEME, ChapterPlan, MusicBible, Themes
from trame.steps import (
    s1_segment,
    s4a_music_bible,
    s4b_chapter_plans,
    s4c_themes,
    s4d_theme_variations,
    s4e_theme_solos,
    s5_generate,
    s6_loop,
)
from trame.tracks import audio_file, first_track, uses_themes

HOST = "127.0.0.1"  # local only: never a public share link
PEAK_COUNT = 400  # bars drawn for the whole waveform
ASSETS = Path(__file__).parent


@dataclass(frozen=True)
class ChapterEntry:
    number: int
    label: str
    available: bool  # a loop exists
    missing_step: str | None  # first step still to run, if any


@dataclass(frozen=True)
class ChapterView:
    loop: Path | None
    status: str  # empty when the loop is ready
    plan: str  # Markdown


def _missing_step(ctx: RunContext, number: int) -> str | None:
    if not s4b_chapter_plans.plan_path(ctx, number).is_file():
        return s4b_chapter_plans.NAME
    if s6_loop.find_loop(ctx, number):
        return None
    generated = all(p.is_file() for p in s5_generate.paths(ctx, number))
    return s6_loop.NAME if generated else s5_generate.NAME


def list_chapters(ctx: RunContext) -> list[ChapterEntry]:
    entries = []
    for chapter in s1_segment.load_index(ctx).chapters:
        missing = _missing_step(ctx, chapter.number)
        label = chapter.heading.strip() or f"Chapter {chapter.number}"
        if missing:
            label += f"  (not ready: run '{missing}')"
        entries.append(ChapterEntry(chapter.number, label, missing is None, missing))
    return entries


def format_plan(plan: ChapterPlan) -> str:
    voices = "\n".join(
        f"- **{v.instrument}** ({v.role}{', motif: ' + v.motif_of if v.motif_of else ''}): {v.phrase}"
        for v in plan.voices
    )
    return (
        f"**{plan.key}, {plan.tempo_bpm} BPM**, valence {plan.valence:+.2f}, arousal {plan.arousal:.2f}\n\n"
        f"**Dramatic function.** {plan.dramatic_function}\n\n"
        f"**Center of gravity.** {plan.center_of_gravity}\n\n"
        f"**Foreground.** {plan.surface_layer}\n\n"
        f"**Undertone.** {plan.undertone_layer}\n\n"
        f"**Voices**\n{voices}\n\n"
        f"**Mood.** {', '.join(plan.mood_words)}; {plan.energy}; {plan.texture}\n\n"
        f"**Continuity.** Kept: {plan.continuity.kept} Changed: {plan.continuity.changed}\n\n"
        f"**Prompt**\n\n> {plan.prompt}\n\n"
        f"**Negative prompt**\n\n> {plan.negative_prompt}"
    )


def format_bible(bible: MusicBible, headings: dict[int, str]) -> str:
    motifs = "\n".join(
        f"- **{m.instrument}** for {m.subject.replace('_', ' ')}: {m.sound}. *Across the book:* {m.transformation}"
        for m in bible.motifs
    )
    arc = "\n".join(
        f"| {e.chapter} | {headings.get(e.chapter, '')} | {e.key} | {e.valence:+.2f} | {e.arousal:.2f} | {e.dramatic_function} |"
        for e in bible.score_arc
    )
    return (
        f"**Concept.** {bible.concept}\n\n"
        f"**Point of view.** {bible.point_of_view}\n\n"
        f"**Style.** {bible.style}\n\n"
        f"**Production.** {bible.production}\n\n"
        f"**Palette.** {', '.join(bible.palette)}\n\n"
        f"**Harmony.** {bible.harmonic_language} Home key: {bible.home_key}; "
        f"tempo {bible.tempo_min_bpm} to {bible.tempo_max_bpm} BPM.\n\n"
        f"**Leitmotifs**\n{motifs}\n\n"
        f"**Kept out.** {', '.join(bible.exclusions) or 'nothing'}\n\n"
        f"**Score arc**\n\n| # | Chapter | Key | Valence | Arousal | Dramatic function |\n"
        f"|---|---|---|---|---|---|\n{arc}"
    )


def book_plan(ctx: RunContext) -> str:
    try:
        bible = s4a_music_bible.load_music_bible(ctx)
    except (PipelineError, OSError):
        return ""
    headings = {c.number: c.heading.strip() for c in s1_segment.load_index(ctx).chapters}
    return format_bible(bible, headings)


def chapter_view(ctx: RunContext, number: int) -> ChapterView:
    missing = _missing_step(ctx, number)
    plan_path = s4b_chapter_plans.plan_path(ctx, number)
    plan = format_plan(ChapterPlan.model_validate_json(plan_path.read_text(encoding="utf-8"))) if plan_path.is_file() else ""
    return ChapterView(
        loop=s6_loop.find_loop(ctx, number) if missing is None else None,
        status="" if missing is None else f"Chapter {number} is not ready: run the '{missing}' step.",
        plan=plan,
    )


def waveform_peaks(path: Path, count: int = PEAK_COUNT) -> list[float]:
    """Peak amplitude of `count` equal slices of the track, scaled to 0..1."""
    data, _ = sf.read(path, always_2d=True, dtype="float32")
    mono = np.abs(data).max(axis=1)
    slices = np.array_split(mono, count)
    peaks = np.array([s.max() if len(s) else 0.0 for s in slices])
    top = peaks.max()
    return [round(float(p), 3) for p in (peaks / top if top > 0 else peaks)]


def file_url(path: Path) -> str:
    """Address of a file served by Gradio (see allowed_paths)."""
    return f"/gradio_api/file={quote(path.resolve().as_posix())}"


def player_value(view: ChapterView) -> dict:
    """What the loop player needs: the file URL (served by Gradio), the waveform, or a message."""
    if view.loop is None:
        return {"src": "", "peaks": "", "message": view.status}
    return {
        "src": file_url(view.loop),
        "peaks": ",".join(map(str, waveform_peaks(view.loop))),
        "message": "",
    }


# --- Melodic themes -----------------------------------------------------------------------


def has_themes(ctx: RunContext) -> bool:
    """Do the tracks of this book play its themes? (Themes may exist for tracks made without them.)"""
    track = first_track(ctx)
    return track is not None and track.guide is not None


def _theme_name(themes: Themes, melody: str) -> str:
    return "Main theme" if melody == MAIN_THEME else next(m.name for m in themes.motifs if m.id == melody)


def _excerpt(ctx: RunContext, number: int, melody: str) -> str:
    path = audio_file(s4e_theme_solos.excerpt_path(ctx, number, melody))
    return f'<audio controls controlslist="nodownload noplaybackrate" preload="none" src="{file_url(path)}"></audio>' if path.is_file() else ""


def _words(identifiers: list[str]) -> str:
    return ", ".join(i.replace("_", " ") for i in identifiers)


def chapter_themes(ctx: RunContext, number: int) -> str:
    """HTML: the melodies of a chapter, how they are varied, and each one played alone."""
    if not has_themes(ctx) or not s4d_theme_variations.variation_path(ctx, number).is_file():
        return ""
    themes, chapter = s4c_themes.load_themes(ctx), s4d_theme_variations.load_variations(ctx, number)
    items = "".join(
        f'<div class="theme"><div class="theme-name">{escape(_theme_name(themes, v.melody))}</div>'
        f"<div>{escape(v.state)}</div>"
        f'<div class="theme-detail">{escape(v.instrument)}: {escape(v.style)} ({escape(_words(v.techniques))})</div>'
        f"{_excerpt(ctx, number, v.melody)}</div>"
        for v in chapter.variations
    )
    return f'<div class="themes"><p>{escape(chapter.reading)}</p>{items}</div>'


def book_themes(ctx: RunContext) -> str:
    """HTML: what each melody of the book stands for, and its versions from chapter to chapter."""
    if not has_themes(ctx):
        return ""
    themes = s4c_themes.load_themes(ctx)
    headings = {c.number: c.heading.strip() or f"Chapter {c.number}" for c in s1_segment.load_index(ctx).chapters}
    melodies = [(MAIN_THEME, "", themes.main_theme), *((m.id, m.kind, m) for m in themes.motifs)]
    items = []
    for melody, kind, m in melodies:
        heard = [e.chapter for e in themes.chapters if melody in {u.melody for u in e.uses}]
        versions = "".join(
            f'<div class="theme-version"><span>{escape(headings[n])}</span>{_excerpt(ctx, n, melody)}</div>' for n in heard
        )
        items.append(
            f'<div class="theme"><div class="theme-name">{escape(_theme_name(themes, melody))}'
            f'<span class="theme-kind">{escape(kind)}</span></div><div>{escape(m.meaning)}</div>'
            f'<div class="theme-detail">{escape(m.evolution)}</div>{versions}</div>'
        )
    return f'<div class="themes"><p>{escape(themes.selection)}</p>{"".join(items)}</div>'


# --- Library, adding books and generation ----------------------------------------

RESULTS_STEP = 10  # search results shown at first, then added by "Show more"
EMPTY_PLAYER = {"src": "", "peaks": "", "message": ""}
NO_BOOK = "No soundtrack yet. Add a book in the **Add a book** tab."
NO_MATCH = "No book matches this search."


def library_choices(config: Config, query: str = "") -> list[tuple[str, str]]:
    return [(b.label, b.book_id) for b in generated_books(config, query)]


def library_note(choices: list, query: str) -> str:
    if choices:
        return ""
    return NO_MATCH if query.strip() else NO_BOOK


def listen_view(config: Config, book_id: str) -> tuple[str, list[tuple[str, int]], int]:
    """(header, chapter choices, first chapter) of a book with a finished soundtrack."""
    info = book_info(config, book_id)
    entries = list_chapters(RunContext(book_id=book_id, config=config))
    header = f"## {info.title}" + (f"\n{info.author}" if info.author else "")
    return header, [(e.label, e.number) for e in entries], entries[0].number


def book_summary(info: BookInfo) -> str:
    lines = [f"## {info.title}"]
    if info.author:
        lines.append(info.author)
    if info.complete:
        lines.append(f"\nIts soundtrack is ready: open it in **My books**.")
        return "\n".join(lines)
    lines.append(f"\n**{info.chapter_count} chapters** found.")
    if info.warnings:
        lines += ["", "Warnings from the segmentation:"] + [f"- {w}" for w in info.warnings]
    return "\n".join(lines)


def model_choices(config: Config) -> list[tuple[str, str]]:
    """(label, key) of every music model in config.toml."""
    return [(m.label, key) for key, m in config.music.models.items()]


def locked_model(config: Config, jobs: Jobs, book_id: str) -> str | None:
    """The model a book must keep: the one its running job or its first tracks use."""
    job = jobs.get(book_id)
    if job and not job.done:
        return job.music_model
    return s5_generate.existing_model(RunContext(book_id=book_id, config=config))


def model_menu(config: Config, jobs: Jobs, book_id: str):
    locked = locked_model(config, jobs, book_id)
    return gr.update(value=locked or config.music.model, interactive=locked is None)


def themes_menu(config: Config, jobs: Jobs, book_id: str, music_model: str | None = None):
    """The "Melodic themes" box: set by the book's running job or first tracks, off for a model
    that cannot follow an audio guide."""
    job = jobs.get(book_id)
    if job and not job.done:
        return gr.update(value=job.themes, interactive=False)
    config = config.with_music_model(music_model) if music_model else config
    ctx = RunContext(book_id=book_id, config=config)
    can_choose = config.music.active.audio_to_audio is not None and first_track(ctx) is None
    return gr.update(value=uses_themes(ctx), interactive=can_choose)


def estimate_message(config: Config, book_id: str, music_model: str | None = None, themes: bool | None = None) -> str:
    if music_model:
        config = config.with_music_model(music_model)
    if themes is not None:
        config = config.with_themes(themes)
    ctx = RunContext(book_id=book_id, config=config)
    config = config.with_themes(uses_themes(ctx))  # a book keeps the choice of its first tracks
    e = estimate_cost(config, s1_segment.load_index(ctx))
    label = config.music.active.label
    if e.solo_tracks:
        audio = f"about {e.solo_tracks} solo tracks for the melodies and {e.generations} chapter tracks with {label}"
    else:
        audio = f"{e.generations} audio tracks of {config.music.active_duration_s:.0f} s with {label}"
    return (
        f"**Estimated cost: about ${e.total_usd:.2f}**  \n"
        f"{e.llm_calls} Claude calls (${e.llm_usd:.2f}) and {audio} (${e.audio_usd:.2f}). "
        "Steps already done are not paid again."
    )


def generation_view(config: Config, jobs: Jobs, info: BookInfo, music_model: str | None, themes: bool | None = None):
    """Book page, generation part: (Generate row visible, cost, progress, timer active).

    While the book's job runs, the button is hidden and the timer keeps the progress moving,
    also when the page is opened again after leaving it.
    """
    if jobs.running(info.book_id):
        return False, "", progress_message(config, jobs, info.book_id), True
    if info.complete:
        return False, "", "", False
    return True, estimate_message(config, info.book_id, music_model, themes), "", False


def progress_bar(percent: int) -> str:
    return (
        f'<div class="gen-progress"><div class="gen-progress-fill" style="width: {percent}%"></div></div>'
        f'<div class="gen-progress-label">{percent}%</div>'
    )


def progress_message(config: Config, jobs: Jobs, book_id: str) -> str:
    info = book_info(config, book_id)
    job = jobs.get(book_id)
    if job:  # the steps of the job, not those of the default config
        config = config.with_music_model(job.music_model).with_themes(job.themes)
    progress = step_progress(config, book_id)
    bar = progress_bar(percent_done(progress))
    steps = " · ".join(f"{name} {done}/{total}" for name, done, total in progress)
    if job and job.error:
        return f"{bar}\n\nThe generation stopped: {job.error}\n\n{steps}\n\nPress **Generate audio tracks** to resume."
    if info.complete:
        return f"{bar}\n\nThe soundtrack is ready: open it in **My books**.\n\n{steps}"
    return f"{bar}\n\nGenerating...\n\n{steps}"


def check_button(enabled: bool):
    """The ✓ button: grey until there is something to add, then in the accent colour."""
    return gr.update(interactive=enabled, variant="primary" if enabled else "secondary")


APP_NAME = "TramAI"
THEME = gr.themes.Default(primary_hue="cyan")  # accent: turquoise blue
TAGLINE = "Your books, scored chapter by chapter"
LOGO = ASSETS / "logo.svg"
HEADER = (
    '<div class="app-header"><div class="app-logo">' + LOGO.read_text(encoding="utf-8") + '</div>'
    '<div><div class="app-title">Tram<span class="app-ai"><span class="app-a">A</span>I</span></div>'
    f'<div class="app-tagline">{TAGLINE}</div></div></div>'
)

CSS = """
.gradio-container { width: 100% !important; max-width: 960px !important; margin-left: auto !important; margin-right: auto !important; }
.narrow { margin-left: 0 !important; margin-right: 0 !important; }
.form:has(> .plain) { background: transparent !important; border: none !important; box-shadow: none !important; gap: 8px; }
.plain { background: transparent !important; border: none !important; box-shadow: none !important; padding: 0 !important; }
.html-container { padding-left: 0 !important; padding-right: 0 !important; }
.search-row { align-items: stretch; }
.generate-row { align-items: flex-end; }
.themes-box { align-self: flex-end; height: 42px; display: flex; align-items: center; }
.search-row button { height: auto !important; min-height: 0 !important; align-self: stretch; }
.app-header { padding: 4px 0 8px; display: flex; align-items: center; gap: 12px; }
.app-logo svg { display: block; width: 52px; height: 52px; }
.app-title { font-size: 32px; font-weight: 600; font-synthesis: none; letter-spacing: 0.01em; line-height: 1.1; }
.app-ai, .app-a { color: var(--color-accent) !important; }
/* Optical correction: the pointed apex of the A looks lower than the flat top of the I. */
.app-a { display: inline-block; transform: scaleY(1.03); transform-origin: 50% 100%; }
.app-tagline { opacity: 0.75; font-size: 0.95em; margin-top: 2px; }
.book-list .wrap { flex-direction: column; gap: 4px; }
.book-list label { width: 100%; border-radius: 6px; padding: 10px 12px; }
.book-list input[type=radio] { display: none; }
.book-list label.selected { border-color: var(--color-accent); background: var(--color-accent-soft); }
.info-button { width: 32px !important; height: 32px !important; min-width: 32px !important; max-width: 32px !important; flex: none !important;
  padding: 0 !important; border-radius: 50% !important; display: flex; align-items: center; justify-content: center;
  font-style: italic; font-family: Georgia, serif; font-weight: 700; line-height: 1; }
.check-button { min-width: 64px; max-width: 64px; font-size: 1.3em; }
.gen-progress { height: 14px; border-radius: 7px; background: var(--neutral-700, #3f3f46); overflow: hidden; }
.gen-progress-fill { height: 100%; background: var(--color-accent); transition: width 0.6s ease; }
.gen-progress-label { margin-top: 4px; font-weight: 600; }
.themes { display: flex; flex-direction: column; gap: 18px; }
.themes p { margin: 0; }
.theme { display: flex; flex-direction: column; gap: 4px; }
.theme-name { font-weight: 600; font-size: 1.05em; }
.theme-kind { margin-left: 8px; font-weight: 400; font-size: 0.85em; opacity: 0.7; }
.theme-detail { opacity: 0.75; font-size: 0.95em; }
.theme audio { width: 100%; max-width: 420px; height: 36px; margin-top: 4px; }
.dark .theme audio { color-scheme: dark; }
.theme-version { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
"""


def build_app(config: Config, book_id: str | None = None, jobs: Jobs | None = None) -> gr.Blocks:
    jobs = jobs or Jobs(config)
    library = library_choices(config)
    if book_id and book_id not in {b for _, b in library}:
        raise PipelineError(f"'{book_id}' has no finished soundtrack: generate it first")

    # --- My books

    def open_book(selected: str | None):
        if not selected:
            return (gr.update(),) * 10
        header, choices, first = listen_view(config, selected)
        ctx = RunContext(book_id=selected, config=config)
        return (
            selected,
            gr.update(visible=False),
            gr.update(visible=True),
            header,
            gr.update(choices=choices, value=first),
            book_plan(ctx),
            gr.update(visible=False),
            book_themes(ctx),
            *(gr.update(visible=has_themes(ctx)),) * 2,
        )

    def back_to_books(query: str):
        choices = library_choices(config, query)
        return (
            gr.update(visible=True),
            gr.update(visible=False),
            gr.update(choices=choices, value=None),
            library_note(choices, query),
            EMPTY_PLAYER,
        )

    def filter_books(query: str):
        choices = library_choices(config, query)
        return gr.update(choices=choices, value=None), library_note(choices, query)

    def refresh_books(query: str):
        # Only the choices: the page loads in the background, and a book may be opening already.
        choices = library_choices(config, query)
        return gr.update(choices=choices), library_note(choices, query)

    def show(selected: str | None, number: int | None):
        if not selected or number is None:
            return EMPTY_PLAYER, "", ""
        ctx = RunContext(book_id=selected, config=config)
        view = chapter_view(ctx, int(number))
        return player_value(view), view.plan, chapter_themes(ctx, int(number))

    # --- Add a book: search

    def result_updates(found: list, shown: int, more: bool, note: str = "", selected: int | None = None):
        visible = found[:shown]
        return (
            found,
            shown,
            more,
            gr.update(choices=[(label, eid) for eid, label in visible], value=selected, visible=bool(visible)),
            gr.update(visible=more or len(found) > shown),
            check_button(selected is not None),
            note,
        )

    def search_gutenberg(query: str):
        if not query.strip():
            return result_updates([], 0, False)
        try:
            page = search(query)
        except CatalogError as e:
            return result_updates([], 0, False, str(e))
        found = [(r.ebook_id, r.label) for r in page]
        return result_updates(found, RESULTS_STEP, bool(page), "" if found else "No English book found.")

    def show_more(query: str, found: list, shown: int, more: bool, selected: int | None):
        shown += RESULTS_STEP
        if more and len(found) < shown:
            try:
                page = search(query, page=len(found) // PAGE_SIZE)
            except CatalogError as e:
                return result_updates(found, shown - RESULTS_STEP, more, str(e), selected)
            known = {eid for eid, _ in found}
            found = found + [(r.ebook_id, r.label) for r in page if r.ebook_id not in known]
            more = bool(page)
        return result_updates(found, shown, more, selected=selected)

    # --- Add a book: segmentation page

    def segment_and_show(get_text):
        """Save and segment the book, then show its page (chapters and cost, or the error)."""
        try:
            text, fallback = get_text()
            info, _ = add_book(config, text, fallback)
        except (CatalogError, PipelineError, ValueError, OSError) as e:
            return (None, gr.update(visible=False), gr.update(visible=True),
                    f"## This book could not be added\n\n{e}", gr.update(visible=False), "", "", gr.update(),
                    gr.update(), gr.Timer(active=False))
        menu = model_menu(config, jobs, info.book_id)
        box = themes_menu(config, jobs, info.book_id, menu["value"])
        show_generate, cost_text, progress_text, timer_active = generation_view(
            config, jobs, info, menu["value"], box["value"]
        )
        return (
            info.book_id,
            gr.update(visible=False),
            gr.update(visible=True),
            book_summary(info),
            gr.update(visible=show_generate),
            cost_text,
            progress_text,
            menu,
            box,
            gr.Timer(active=timer_active),
        )

    def add_from_search(ebook_id: int | None):
        return segment_and_show(lambda: (download_text(int(ebook_id)), f"Gutenberg book {ebook_id}"))

    def add_from_link(url: str):
        return segment_and_show(lambda: (download_text(ebook_id_from_url(url)), "Gutenberg book"))

    def add_from_file(path: str | None):
        return segment_and_show(lambda: (read_upload(Path(path)), Path(path).stem.replace("_", " ")))

    def choose_model(selected: str | None, music_model: str | None):
        if not selected:
            return gr.update(), ""
        box = themes_menu(config, jobs, selected, music_model)
        return box, estimate_message(config, selected, music_model, box["value"])

    def generate_tracks(selected: str | None, music_model: str | None, themes: bool):
        if selected:
            jobs.start(selected, locked_model(config, jobs, selected) or music_model, themes)
        return gr.update(visible=False), progress_message(config, jobs, selected) if selected else "", gr.Timer(active=True)

    def tick(selected: str | None, query: str):
        if not selected:
            return "", gr.Timer(active=False), gr.update(), gr.update(), gr.update()
        message = progress_message(config, jobs, selected)
        if jobs.running(selected):
            return message, gr.Timer(active=True), gr.update(), gr.update(), gr.update()
        job = jobs.get(selected)
        choices = library_choices(config, query)
        return (
            message,
            gr.Timer(active=False),
            gr.update(visible=bool(job and job.error)),  # offer to resume, with the same model
            gr.update(choices=choices),
            library_note(choices, query),
        )

    def back_to_add():
        return gr.update(visible=True), gr.update(visible=False), gr.Timer(active=False)

    with gr.Blocks(title=APP_NAME) as demo:
        book = gr.State(book_id)
        added = gr.State(None)
        found = gr.State([])
        shown = gr.State(0)
        more = gr.State(False)
        gr.HTML(HEADER)
        with gr.Tabs():
            with gr.Tab("My books"):
                with gr.Column(visible=book_id is None, elem_classes="narrow") as library_page:
                    book_search = gr.Textbox(placeholder="Search by title or author", show_label=False, elem_classes="plain")
                    library_empty = gr.Markdown(library_note(library, ""))
                    books = gr.Radio(choices=library, value=None, show_label=False, elem_classes=["book-list", "plain"])
                with gr.Column(visible=book_id is not None) as player_page:
                    with gr.Row():
                        back_books = gr.Button("← Back", size="sm", scale=0, min_width=90)
                    header = gr.Markdown()
                    chapter = gr.Dropdown(choices=[], label="Chapter", elem_classes=["plain", "narrow"])
                    player = gr.HTML(
                        value=EMPTY_PLAYER,
                        html_template=(ASSETS / "loop_player.html").read_text(encoding="utf-8"),
                        css_template=(ASSETS / "loop_player.css").read_text(encoding="utf-8"),
                        js_on_load=(ASSETS / "loop_player.js").read_text(encoding="utf-8"),
                        elem_classes="plain",
                    )
                    with gr.Row():
                        info_button = gr.Button("i", size="sm", scale=0, min_width=32, elem_classes="info-button")
                    with gr.Column(visible=False) as info_panel:
                        with gr.Accordion("Chapter themes", open=False, visible=False) as chapter_themes_panel:
                            chapter_melodies = gr.HTML()
                        with gr.Accordion("Book themes", open=False, visible=False) as book_themes_panel:
                            book_melodies = gr.HTML()
                        with gr.Accordion("Chapter musical plan", open=False):
                            plan = gr.Markdown()
                        with gr.Accordion("Book musical plan", open=False):
                            bible = gr.Markdown()
            with gr.Tab("Add a book"):
                with gr.Column(elem_classes="narrow") as add_page:
                    with gr.Tabs():
                        with gr.Tab("Search Gutenberg"):
                            with gr.Row(equal_height=True, elem_classes="search-row"):
                                query = gr.Textbox(placeholder="Title or author", show_label=False, scale=4, elem_classes="plain")
                                search_button = gr.Button("Search", scale=1, min_width=100)
                            search_note = gr.Markdown()
                            results = gr.Radio(choices=[], show_label=False, visible=False, elem_classes=["book-list", "plain"])
                            with gr.Row():
                                show_more_button = gr.Button("Show more", visible=False)
                                search_check = gr.Button("✓", interactive=False, elem_classes="check-button")
                        with gr.Tab("Gutenberg link"):
                            link = gr.Textbox(placeholder="https://www.gutenberg.org/ebooks/46", show_label=False, elem_classes="plain")
                            link_check = gr.Button("✓", interactive=False, elem_classes="check-button")
                        with gr.Tab("Upload a file"):
                            upload = gr.File(file_types=[".txt", ".epub"], type="filepath", show_label=False, elem_classes="plain")
                            file_check = gr.Button("✓", interactive=False, elem_classes="check-button")
                with gr.Column(visible=False) as book_page:
                    with gr.Row():
                        back_add = gr.Button("← Back", size="sm", scale=0, min_width=90)
                    summary = gr.Markdown()
                    with gr.Column(visible=False) as generate_row:
                        with gr.Row(equal_height=True, elem_classes="generate-row"):
                            music_model = gr.Dropdown(
                                choices=model_choices(config), value=config.music.model, label="Music model",
                                scale=0, min_width=240, elem_classes="plain",
                            )
                            themes_box = gr.Checkbox(
                                value=config.uses_themes, label="Melodic themes", scale=0, min_width=150,
                                elem_classes=["plain", "themes-box"],
                            )
                            generate = gr.Button("Generate audio tracks", variant="primary", scale=0, min_width=220)
                        cost = gr.Markdown()
                    progress = gr.Markdown(sanitize_html=False)  # our own progress bar
                    timer = gr.Timer(2.0, active=False)

        # My books
        book_search.change(filter_books, book_search, [books, library_empty])
        demo.load(refresh_books, book_search, [books, library_empty])  # books made since the server started
        book_outputs = [
            book, library_page, player_page, header, chapter, bible, info_panel,
            book_melodies, chapter_themes_panel, book_themes_panel,
        ]  # fmt: skip
        # Opening a book shows its chapter itself: from chapter 1 of a book to chapter 1 of another,
        # the menu keeps its value and sends no event. Back in the list, nothing is selected: empty player.
        chapter_outputs = [player, plan, chapter_melodies]
        books.change(open_book, books, book_outputs).then(show, [books, chapter], chapter_outputs)
        info_open = gr.State(False)
        info_button.click(lambda shown: (not shown, gr.update(visible=not shown)), info_open, [info_open, info_panel])
        books.change(lambda: False, None, info_open)
        chapter.input(show, [book, chapter], chapter_outputs)
        back_books.click(back_to_books, book_search, [library_page, player_page, books, library_empty, player])
        if book_id:
            demo.load(lambda: open_book(book_id), None, book_outputs).then(show, [book, chapter], chapter_outputs)

        # Add a book
        result_outputs = [found, shown, more, results, show_more_button, search_check, search_note]
        search_button.click(search_gutenberg, query, result_outputs)
        query.submit(search_gutenberg, query, result_outputs)
        show_more_button.click(show_more, [query, found, shown, more, results], result_outputs)
        results.change(lambda v: check_button(v is not None), results, search_check)
        link.change(lambda url: check_button(bool(url.strip())), link, link_check)
        upload.change(lambda path: check_button(bool(path)), upload, file_check)

        page_outputs = [added, add_page, book_page, summary, generate_row, cost, progress, music_model, themes_box, timer]
        search_check.click(add_from_search, results, page_outputs)
        link_check.click(add_from_link, link, page_outputs)
        file_check.click(add_from_file, upload, page_outputs)
        back_add.click(back_to_add, None, [add_page, book_page, timer])
        music_model.input(choose_model, [added, music_model], [themes_box, cost])
        themes_box.input(
            lambda b, m, t: estimate_message(config, b, m, t) if b else "", [added, music_model, themes_box], cost
        )
        generate.click(generate_tracks, [added, music_model, themes_box], [generate_row, progress, timer])
        timer.tick(tick, [added, book_search], [progress, timer, generate_row, books, library_empty])
    return demo


def launch(config: Config, book_id: str | None = None, port: int | None = None) -> None:
    build_app(config, book_id).launch(
        server_name=HOST,
        server_port=port,
        share=False,
        css=CSS,
        theme=THEME,
        favicon_path=str(LOGO),
        allowed_paths=[str(config.paths.runs_dir.resolve())],
    )
