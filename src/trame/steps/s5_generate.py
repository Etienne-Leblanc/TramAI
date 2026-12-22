"""Step 5: one paid generation per chapter, from its plan and, with melodic themes, from its audio guide."""

from __future__ import annotations

from pathlib import Path

from trame.music import MusicRequest, make_music_generator
from trame.pipeline import PipelineError, RunContext, Step, write_bytes_atomic, write_text_atomic
from trame.schemas import GeneratedTrack
from trame.steps import s1_segment, s4b_chapter_plans, s4e_theme_solos
from trame.tracks import AUDIO_DIR, first_track, uses_themes

NAME = "generate"


def paths(ctx: RunContext, number: int) -> tuple[Path, Path]:
    base = ctx.run_dir / AUDIO_DIR / f"chapter_{number:02d}"
    return base.with_suffix(".wav"), base.with_suffix(".json")


def load_track(ctx: RunContext, number: int) -> tuple[bytes, GeneratedTrack]:
    wav, meta = paths(ctx, number)
    if not (wav.is_file() and meta.is_file()):
        raise PipelineError(f"No audio for chapter {number} at {wav}: run the '{NAME}' step first")
    return wav.read_bytes(), GeneratedTrack.model_validate_json(meta.read_text(encoding="utf-8"))


def existing_model(ctx: RunContext) -> str | None:
    """The music model of the tracks already generated for this book, if any."""
    track = first_track(ctx)
    return track.model if track else None


def outputs(ctx: RunContext) -> list[Path]:
    index = s1_segment.load_index(ctx)
    return [p for c in index.chapters if ctx.wants_chapter(c.number) for p in paths(ctx, c.number)]


def run(ctx: RunContext) -> None:
    index = s1_segment.load_index(ctx)
    todo = [
        c for c in index.chapters if ctx.wants_chapter(c.number) and any(ctx.needs(p) for p in paths(ctx, c.number))
    ]
    if not todo:
        return
    music = ctx.config.music
    # One soundtrack, one model: never mix models within a book.
    kept = [c.number for c in index.chapters if c not in todo and paths(ctx, c.number)[1].is_file()]
    for number in kept:
        model = load_track(ctx, number)[1].model
        if model != music.model:
            raise PipelineError(
                f"Chapter {number} was generated with '{model}', not '{music.model}': "
                f"use '{model}' to finish this soundtrack"
            )
    # Every plan and guide is loaded before the first paid call.
    plans = {c.number: s4b_chapter_plans.load_chapter_plan(ctx, c.number) for c in todo}
    guided = uses_themes(ctx)
    guides = {c.number: s4e_theme_solos.load_guide(ctx, c.number)[1] for c in todo} if guided else {}
    noise = ctx.config.themes.final_noise if guided else None
    generator = make_music_generator(ctx.config, ctx.costs)

    for chapter in todo:
        plan, guide = plans[chapter.number], guides.get(chapter.number)
        request = MusicRequest(
            prompt=plan.prompt,
            negative_prompt=plan.negative_prompt if generator.supports_negative_prompt else "",
            duration_s=guide.duration_s if guide else music.active_duration_s,
            seed=music.seed,
            guide=s4e_theme_solos.load_guide(ctx, chapter.number)[0] if guide else None,
            guide_noise=noise,
        )
        out = generator.generate(request, step=NAME)
        wav, meta = paths(ctx, chapter.number)
        write_bytes_atomic(wav, out.audio)  # what was paid for is saved first
        track = GeneratedTrack(
            chapter=chapter.number,
            prompt=request.prompt,
            negative_prompt=request.negative_prompt,
            requested_bpm=plan.tempo_bpm,
            requested_duration_s=request.duration_s,
            requested_seed=request.seed,
            seed=out.seed,
            model=out.model,
            generation_time_s=out.generation_time_s,
            cost_usd=out.cost_usd,
            guide=guide,
            guide_noise=noise,
        )
        write_text_atomic(meta, track.model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=outputs, run=run)
