"""Command-line interface: `trame run`, `trame player` and helper commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import typer
from pydantic import BaseModel, Field

from trame import reference as ref_mod
from trame.config import DEFAULT_CONFIG_PATH, ConfigError, load_config
from trame.costs import CostLog
from trame.llm import LLMError, make_llm_client
from trame.prompts import load_prompt
from trame.music import make_music_generator
from trame.pipeline import PipelineError, RunContext, parse_chapters, parse_steps, run_pipeline
from trame.steps import STEPS
from trame.tracks import check_not_packaged

LLM_CHECK_STEP = "llm_check"
LLM_CHECK_BOOK_ID = "_llm_check"
LLM_CHECK_PASSAGE = (
    "Marley was dead: to begin with. There is no doubt whatever about that. "
    "The register of his burial was signed by the clergyman, the clerk, the undertaker, and the chief mourner."
)


class MoodCheck(BaseModel):
    mood: Literal["calm", "joyful", "tense", "dark", "melancholic", "mysterious"]
    reason: str = Field(description="One short sentence.")

app = typer.Typer(no_args_is_help=True, add_completion=False)

ConfigOption = Annotated[Path, typer.Option("--config", help="Path to config.toml.")]
BookOption = Annotated[str, typer.Option("--book", help="Book id (name of runs/<book_id>/).")]


@app.command()
def run(
    book: BookOption,
    chapters: Annotated[str | None, typer.Option(help="Chapter selection, e.g. 1-5 or 1-3,7.")] = None,
    steps: Annotated[str | None, typer.Option(help="Comma-separated step names (default: all).")] = None,
    force: Annotated[bool, typer.Option("--force", help="Recompute outputs that already exist.")] = False,
    themes: Annotated[
        bool | None,
        typer.Option("--themes/--no-themes", help="Melodic themes (default: config.toml). A book keeps its first choice."),
    ] = None,
    config: ConfigOption = DEFAULT_CONFIG_PATH,
) -> None:
    """Run the pipeline on a book."""
    try:
        cfg = load_config(config)
        cfg = cfg if themes is None else cfg.with_themes(themes)
        ctx = RunContext(
            book_id=book,
            config=cfg,
            chapters=parse_chapters(chapters) if chapters else None,
            force=force,
        )
        check_not_packaged(ctx)
        results = run_pipeline(ctx, parse_steps(steps) if steps else None, STEPS)
    except (ConfigError, PipelineError) as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None

    if not results:
        typer.echo("No steps to run.")
        return
    for name, status in results.items():
        typer.echo(f"{name}: {status.value}")
    typer.echo(f"Total cost so far for {book}: ${ctx.costs.total():.4f}")


@app.command()
def reference(
    ids: Annotated[str | None, typer.Option(help="Comma-separated reference ids, e.g. A,C (default: all).")] = None,
    force: Annotated[bool, typer.Option("--force", help="Regenerate references that already exist.")] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before paid calls.")] = False,
    config: ConfigOption = DEFAULT_CONFIG_PATH,
) -> None:
    """Generate the reference music prompts (paid) and report automatic measurements."""
    try:
        cfg = load_config(config)
        ref_set = ref_mod.load_reference_set(cfg.paths.prompts_dir)
        refs = ref_set.select(parse_steps(ids) if ids else None)
        out_dir = cfg.run_dir(ref_mod.REFERENCE_BOOK_ID)
        todo = ref_mod.pending(refs, out_dir, force)

        if todo:
            price = cfg.music.active.price_for(ref_set.duration_s)
            typer.echo(
                f"{len(todo)} paid generation(s) with {cfg.music.model} "
                f"({', '.join(r.id for r in todo)}): about ${len(todo) * price:.4f}"
            )
            if not yes and not typer.confirm("Continue?"):
                raise typer.Exit(code=1)
            costs = CostLog(out_dir)
            generator = make_music_generator(cfg, costs)
            for r in todo:
                typer.echo(f"Generating {r.id}...")
                ref_mod.generate_one(r, ref_set, generator, out_dir)
    except (ConfigError, PipelineError) as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None

    typer.echo("")
    typer.echo(f"{'id':<3} {'mood':<8} {'dur (s)':>8} {'bpm req':>8} {'bpm det':>8} {'gen (s)':>8} {'cost':>8}  file")
    for r in refs:
        res = ref_mod.load_result(out_dir, r)
        m = res.metrics
        typer.echo(
            f"{res.id:<3} {res.mood:<8} {m.duration_s:>8.1f} {res.requested_bpm:>8.0f} {m.detected_bpm:>8.1f} "
            f"{res.generation_time_s:>8.1f} {res.cost_usd:>8.4f}  {ref_mod.paths(out_dir, r)[0]}"
        )
    typer.echo(f"Total reference cost so far: ${CostLog(out_dir).total():.4f}")


@app.command("llm-check")
def llm_check(
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before the paid call.")] = False,
    config: ConfigOption = DEFAULT_CONFIG_PATH,
) -> None:
    """One small paid call to check the API key, structured outputs and the cost journal."""
    try:
        cfg = load_config(config)
        model = cfg.llm.model_for(LLM_CHECK_STEP)
        prompt = load_prompt(cfg.paths.prompts_dir, LLM_CHECK_STEP)
        typer.echo(f"1 paid call to {model} (well under $0.01)")
        if not yes and not typer.confirm("Continue?"):
            raise typer.Exit(code=1)
        costs = CostLog(cfg.run_dir(LLM_CHECK_BOOK_ID))
        client = make_llm_client(cfg, costs)
        system, user = prompt.render(passage=LLM_CHECK_PASSAGE)
        result = client.complete(step=LLM_CHECK_STEP, system=system, user=user, output_type=MoodCheck)
    except (ConfigError, LLMError) as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None

    entry = costs.entries()[-1]
    typer.echo(f"mood: {result.mood}")
    typer.echo(f"reason: {result.reason}")
    typer.echo(
        f"model: {entry.model}, tokens in/out: {entry.input_tokens}/{entry.output_tokens}, cost: ${entry.cost_usd:.6f}"
    )


@app.command("seg-report")
def seg_report(
    expected: Annotated[Path, typer.Option("--expected", help="Expected segmentation of the reference corpus.")] = (
        Path("data/segmentation_expected.toml")
    ),
    arbiter: Annotated[
        bool, typer.Option("--arbiter", help="Ask the LLM arbiter about doubtful books (paid, answers cached).")
    ] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before paid calls.")] = False,
    config: ConfigOption = DEFAULT_CONFIG_PATH,
) -> None:
    """Segment the reference corpus and compare with the expected chapters (free without --arbiter)."""
    from trame.segment_arbiter import NAME as ARBITER_STEP
    from trame.segmentation_report import evaluate, format_report, load_expected

    try:
        cfg = load_config(config)
        corpus = load_expected(expected)
        results = evaluate(cfg, corpus)
        doubtful = [r.book_id for r in results if r.doubts]
        if arbiter and doubtful:
            typer.echo(
                f"{len(doubtful)} doubtful book(s) ({', '.join(doubtful)}): at most {len(doubtful)} paid call(s) "
                f"to {cfg.llm.model_for(ARBITER_STEP)}, plus one retry each if an answer is rejected; "
                "under $0.01 each. Cached answers are free."
            )
            if not yes and not typer.confirm("Continue?"):
                raise typer.Exit(code=1)
            results = evaluate(cfg, corpus, arbiter=True)
    except (ConfigError, OSError, ValueError) as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(format_report(results))


@app.command()
def themes(
    book: BookOption,
    force: Annotated[bool, typer.Option("--force", help="Compose everything again.")] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before the paid calls.")] = False,
    config: ConfigOption = DEFAULT_CONFIG_PATH,
) -> None:
    """Compose the melodies of a book and their variation for each chapter (paid, once), and write previews (free)."""
    from trame.steps import s4c_themes, s4d_theme_variations
    from trame.theme_previews import preview_dir, write_previews

    try:
        cfg = load_config(config)
        ctx = RunContext(book_id=book, config=cfg, force=force)
        todo = s4d_theme_variations.missing_calls(ctx)
        if todo.themes or todo.chapters:
            typer.echo(
                f"{todo.calls} paid call(s) (themes: {int(todo.themes)}, chapters: {todo.chapters}), "
                f"about ${todo.cost_usd:.2f}; at most about ${todo.cost_usd * 2.3:.2f} if every answer is sent back once."
            )
            if not yes and not typer.confirm("Continue?"):
                raise typer.Exit(code=1)
            if todo.themes:
                s4c_themes.compose(ctx)
            s4d_theme_variations.run(ctx)
        write_previews(ctx)
        result = s4c_themes.load_themes(ctx)
        chapters = [s4d_theme_variations.load_variations(ctx, e.chapter) for e in result.chapters]
    except (ConfigError, LLMError, PipelineError) as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None

    main = result.main_theme
    typer.echo(f"Main theme ({main.instrument}): {main.meaning}")
    for m in result.motifs:
        typer.echo(f"- {m.name} [{m.kind}, {m.instrument}]: {m.meaning}")
    for c in chapters:
        typer.echo(f"Chapter {c.chapter} ({c.key}, {c.tempo_bpm:g} BPM, {c.beats_per_bar} beats per bar)")
        for v in c.variations:
            kept = s4d_theme_variations.variation_identity(result.melody(v.melody)[0], v)
            typer.echo(
                f"  - {v.melody}: {v.style} [{', '.join(v.techniques)}] "
                f"(likeness {kept.whole:.0%}, opening {kept.head:.0%})"
            )
    weak = s4c_themes.weaknesses(result)
    for c in chapters:
        weak += [f"chapter {c.chapter}, {w}" for w in s4d_theme_variations.weaknesses(c, result)]
    for w in weak:
        typer.echo(f"Weak point: {w}")
    typer.echo(f"MIDI files and previews: {preview_dir(ctx)}")
    typer.echo(f"Total cost so far for {book}: ${ctx.costs.total():.4f}")


@app.command()
def player(
    book: Annotated[str | None, typer.Option("--book", help="Book to open first (default: first in the library).")] = None,
    port: Annotated[int | None, typer.Option(help="Local port (default: Gradio picks one).")] = None,
    config: ConfigOption = DEFAULT_CONFIG_PATH,
) -> None:
    """Launch the local Gradio player: library, adding books, generation and listening."""
    from trame.player.app import launch

    try:
        launch(load_config(config), book_id=book, port=port)
    except (ConfigError, PipelineError) as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None


@app.command()
def package(
    out: Annotated[Path, typer.Option(help="Archive to write.")] = Path("dist/TramAI.zip"),
    extra: Annotated[list[Path] | None, typer.Option(help="File to add in annexes/ (repeat for several).")] = None,
    light: Annotated[bool, typer.Option("--light", help="Ogg Vorbis tracks instead of FLAC: a much smaller archive.")] = False,
    config: ConfigOption = DEFAULT_CONFIG_PATH,
) -> None:
    """Make one archive of the application, its history and the finished soundtracks (free, no key inside)."""
    from trame.package import PackageError, build_package

    try:
        done = build_package(load_config(config), out, extras=extra or [], light=light)
    except (ConfigError, PackageError, PipelineError, OSError) as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(f"{done.path}: {done.books} soundtracks, {done.tracks} tracks, {done.path.stat().st_size / 1e6:.0f} MB")
    if done.texts_left_out:
        typer.echo(f"Text left out (under copyright): {', '.join(done.texts_left_out)}")
