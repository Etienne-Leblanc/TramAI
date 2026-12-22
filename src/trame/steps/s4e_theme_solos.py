"""Step 4e: each instrument replays its melodies alone, then the best takes become the guide of each chapter.

One paid track per instrument for the whole book (more for a long book): the price does
not depend on the length, so a track holds the passages of every chapter, several times.
A passage whose melody was lost is tried once more. What is paid for is saved at once,
and a passage already played is never paid again.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from string import Template

from trame.looping import write_wav
from trame.music import MusicGenerator, MusicRequest, make_music_generator
from trame.pipeline import PipelineError, RunContext, Step, write_bytes_atomic, write_text_atomic
from trame.prompts import load_text
from trame.schemas import ChapterVariations, GuideLine, SoloTake, SoloTrack, ThemeGuide
from trame.steps import s1_segment, s4a_music_bible, s4d_theme_variations
from trame.synth import SAMPLE_RATE
from trame.theme_guide import (
    Passage,
    SoloPlan,
    assemble,
    chapter_passages,
    cut_take,
    cycle_beats,
    guide_shape,
    is_synthetic,
    plan_solos,
    render_seconds,
    score_takes,
)
from trame.tracks import uses_themes

NAME = "theme_solos"
SOLO_DIR = "theme_solos"
GUIDE_DIR = s4d_theme_variations.GUIDE_DIR
_PARALLEL = 4  # paid calls at the same time


def paths(ctx: RunContext, number: int) -> tuple[Path, Path]:
    """The stereo guide of a chapter and its description."""
    base = ctx.run_dir / GUIDE_DIR / f"chapter_{number:02d}"
    return base.with_suffix(".wav"), base.with_suffix(".json")


def excerpt_path(ctx: RunContext, number: int, melody: str) -> Path:
    """The take chosen for a melody of a chapter, to listen to it alone."""
    return ctx.run_dir / GUIDE_DIR / f"chapter_{number:02d}_{melody}.wav"


def load_guide(ctx: RunContext, number: int) -> tuple[bytes, ThemeGuide]:
    wav, meta = paths(ctx, number)
    if not (wav.is_file() and meta.is_file()):
        raise PipelineError(f"No audio guide for chapter {number} at {wav}: run the '{NAME}' step first")
    return wav.read_bytes(), ThemeGuide.model_validate_json(meta.read_text(encoding="utf-8"))


def outputs(ctx: RunContext) -> list[Path]:
    index = s1_segment.load_index(ctx)
    return [p for c in index.chapters if ctx.wants_chapter(c.number) for p in paths(ctx, c.number)]


@dataclass(frozen=True)
class Choice:
    """The best take of a passage so far."""

    solo: Path
    take: SoloTake
    tries: int  # solo tracks that hold this passage

    def good_enough(self, min_heard: float, min_harmony: float) -> bool:
        return self.take.harmony >= min_harmony if self.take.heard is None else self.take.heard >= min_heard


def _best(tracks: dict[Path, SoloTrack]) -> dict[str, Choice]:
    """By Passage.key."""
    best: dict[str, Choice] = {}
    tries: dict[str, set[Path]] = {}
    for path, track in tracks.items():
        for take in track.takes:
            tries.setdefault(take.passage, set()).add(path)
            known = best.get(take.passage)
            if known is None or (take.heard or 0, take.harmony) > (known.take.heard or 0, known.take.harmony):
                best[take.passage] = Choice(path, take, 0)
    return {key: Choice(c.solo, c.take, len(tries[key])) for key, c in best.items()}


def solo_prompt(prompts_dir: Path, plan: SoloPlan) -> str:
    """prompts/theme_solo_lead.txt if the track holds a melody, theme_solo_backing.txt otherwise."""
    name = re.sub(r"^solo\s+", "", plan.instrument.strip(), flags=re.IGNORECASE)
    part = "lead" if any(p.part == "lead" for p in plan.passages) else "backing"
    player = f"a small section of {name}" if name.lower().endswith("strings") else f"a solo {name}"
    return Template(load_text(prompts_dir, f"theme_solo_{part}")).substitute(player=player)


class _Solos:
    """The solo tracks of a book: on disk, and to come."""

    def __init__(self, ctx: RunContext, generator: MusicGenerator | None) -> None:
        self.ctx = ctx
        self.settings = ctx.config.themes
        self.generator = generator
        self.dir = ctx.run_dir / SOLO_DIR
        self.tracks: dict[Path, SoloTrack] = {}
        if not ctx.force:
            for meta in sorted(self.dir.glob("*.json")):
                if meta.with_suffix(".wav").is_file():
                    self.tracks[meta.with_suffix(".wav")] = SoloTrack.model_validate_json(meta.read_text(encoding="utf-8"))

    def _next_path(self, instrument: str, reserved: set[Path]) -> Path:
        slug = re.sub(r"[^a-z0-9]+", "_", instrument.lower()).strip("_")
        n = 1
        while (path := self.dir / f"{slug}_{n}.wav") in self.tracks or path in reserved:
            n += 1
        reserved.add(path)
        return path

    def generate(self, plans: list[SoloPlan], *, attempt: int) -> None:
        """Paid. Every track is saved as soon as it arrives, even if another one fails."""
        if not plans:
            return
        self.generator = self.generator or make_music_generator(self.ctx.config, self.ctx.costs)
        reserved: set[Path] = set()
        prompts_dir = self.ctx.config.paths.prompts_dir
        jobs = [(plan, self._next_path(plan.instrument, reserved), solo_prompt(prompts_dir, plan)) for plan in plans]
        seed = self.ctx.config.music.seed

        def play(job: tuple[SoloPlan, Path, str]) -> tuple[Path, SoloTrack]:
            plan, path, prompt = job
            request = MusicRequest(
                prompt=prompt,
                negative_prompt=self.ctx.config.music_plan.base_negative_prompt,
                duration_s=plan.length_s,
                seed=None if seed is None else seed + attempt,
                guide=plan.audio(),
                guide_noise=self.settings.solo_noise,
            )
            out = self.generator.generate(request, step=NAME)
            write_bytes_atomic(path, out.audio)
            track = SoloTrack(
                instrument=plan.instrument,
                prompt=request.prompt,
                noise=self.settings.solo_noise,
                seed=out.seed,
                duration_s=plan.length_s,
                cost_usd=out.cost_usd,
                takes=[
                    SoloTake(
                        passage=s.passage.key,
                        chapter=s.passage.chapter,
                        melody=s.passage.melody,
                        part=s.passage.part,
                        take=s.take,
                        start_s=s.start_s,
                        length_s=s.passage.length_s,
                        heard=s.heard,
                        harmony=s.harmony,
                    )
                    for s in score_takes(plan, out.audio)
                ],
            )
            write_text_atomic(path.with_suffix(".json"), track.model_dump_json(indent=2))
            return path, track

        with ThreadPoolExecutor(_PARALLEL) as pool:
            futures = [pool.submit(play, job) for job in jobs]
        errors = [e for f in futures if (e := f.exception())]
        self.tracks |= dict(f.result() for f in futures if not f.exception())
        if errors:
            raise errors[0]

    def cover(self, passages: list[Passage]) -> dict[str, Choice]:
        """The best take of every passage, after paying for the missing ones and one retry of the bad ones."""
        have = _best(self.tracks)
        self.generate(plan_solos([p for p in passages if p.key not in have], self.settings), attempt=0)
        have = _best(self.tracks)
        limits = self.settings.solo_min_heard, self.settings.solo_min_harmony
        lost = [p for p in passages if have[p.key].tries < 2 and not have[p.key].good_enough(*limits)]
        self.generate(plan_solos(lost, self.settings), attempt=1)
        return _best(self.tracks)


def _unique(passages: list[Passage]) -> list[Passage]:
    return list({p.key: p for p in passages}.values())


def _write_guide(ctx: RunContext, chapter: ChapterVariations, choices: dict[str, Choice], palette: list[str]) -> None:
    settings, loop = ctx.config.themes, ctx.config.loop
    beats = cycle_beats(chapter, settings.pause_bars)
    shape = guide_shape(
        beats * 60 / chapter.tempo_bpm,
        min_loop_s=settings.min_loop_s,
        before_s=loop.trim_start_s,
        after_s=loop.crossfade_s + loop.trim_end_s,
    )
    lines, described = [], []
    for p in chapter_passages(chapter, settings.pause_bars):
        choice = choices.get(p.key)
        if choice:
            mono = cut_take(choice.solo.read_bytes(), choice.take.start_s, p.length_s)
        else:  # a synth pad: our synth is the right instrument
            mono = render_seconds(list(p.notes), p.length_s)
        lines.append((p, mono))
        described.append(
            GuideLine(
                melody=p.melody,
                part=p.part,
                instrument=p.instrument,
                solo=choice.solo.name if choice else None,
                take=choice.take.take if choice else None,
                heard=choice.take.heard if choice else None,
                harmony=choice.take.harmony if choice else None,
            )
        )
        if p.part == "lead":
            peak = max(abs(mono).max(), 1e-9)
            excerpt = write_wav(mono * (0.7 / peak), SAMPLE_RATE, "PCM_16")
            write_bytes_atomic(excerpt_path(ctx, chapter.chapter, p.melody), excerpt)
    wav, meta = paths(ctx, chapter.chapter)
    write_bytes_atomic(wav, assemble(lines, shape, palette))
    guide = ThemeGuide(
        chapter=chapter.chapter,
        beats_per_bar=chapter.beats_per_bar,
        bars=round(beats / chapter.beats_per_bar) * shape.cycles,
        cycles=shape.cycles,
        start_s=shape.start_s,
        loop_s=shape.loop_s,
        duration_s=shape.duration_s,
        lines=described,
    )
    write_text_atomic(meta, guide.model_dump_json(indent=2))


def run(ctx: RunContext, generator: MusicGenerator | None = None) -> None:
    index = s1_segment.load_index(ctx)
    todo = [c.number for c in index.chapters if ctx.wants_chapter(c.number) and any(ctx.needs(p) for p in paths(ctx, c.number))]
    if not todo:
        return
    chapters = [s4d_theme_variations.load_variations(ctx, n) for n in todo]  # all of them, before paying
    palette = s4a_music_bible.load_music_bible(ctx).palette
    passages = [p for c in chapters for p in chapter_passages(c, ctx.config.themes.pause_bars)]
    choices = _Solos(ctx, generator).cover(_unique([p for p in passages if not is_synthetic(p.instrument)]))
    for chapter in chapters:
        _write_guide(ctx, chapter, choices, palette)


STEP = Step(name=NAME, outputs=outputs, run=run, enabled=uses_themes)
