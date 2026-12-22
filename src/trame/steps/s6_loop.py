"""Step 6: cut each generated track to whole bars and close it with a crossfade (free).

A track with melodic themes is cut on the cycle of its guide, so that the seam never
falls in the middle of a melody. The notes of the themes are then looked for in the loop.
"""

from __future__ import annotations

from pathlib import Path

from trame.looping import LoopCut, LoopError, apply_cut, detect_beats, fold_tempo, plan_cut, read_audio, write_wav
from trame.pipeline import PipelineError, RunContext, Step, write_bytes_atomic, write_text_atomic
from trame.schemas import LoopInfo, ThemeGuide
from trame.steps import s1_segment, s4d_theme_variations, s5_generate
from trame.theme_guide import MelodyKept, guide_score, melody_kept, spectrum
from trame.tracks import LOOP_DIR, audio_file

NAME = "loop"


def paths(ctx: RunContext, number: int) -> tuple[Path, Path]:
    base = ctx.run_dir / LOOP_DIR / f"chapter_{number:02d}"
    return base.with_suffix(".wav"), base.with_suffix(".json")


def find_loop(ctx: RunContext, number: int) -> Path | None:
    """The finished loop of a chapter, in any format, if there is one."""
    wav, meta = paths(ctx, number)
    loop = audio_file(wav)
    return loop if loop.is_file() and meta.is_file() else None


def outputs(ctx: RunContext) -> list[Path]:
    index = s1_segment.load_index(ctx)
    return [p for c in index.chapters if ctx.wants_chapter(c.number) for p in paths(ctx, c.number)]


def _melody_kept(ctx: RunContext, number: int, guide: ThemeGuide, loop: bytes) -> MelodyKept:
    chapter = s4d_theme_variations.load_variations(ctx, number)
    return melody_kept(spectrum(loop), guide_score(chapter, guide.cycles, pause_bars=ctx.config.themes.pause_bars))


def run(ctx: RunContext) -> None:
    index = s1_segment.load_index(ctx)
    settings = ctx.config.loop
    for chapter in index.chapters:
        wav_path, meta_path = paths(ctx, chapter.number)
        if not ctx.wants_chapter(chapter.number) or not any(ctx.needs(p) for p in (wav_path, meta_path)):
            continue
        audio, track = s5_generate.load_track(ctx, chapter.number)
        data, sr, subtype = read_audio(audio)
        detected, beats = detect_beats(data.mean(axis=1), sr)
        trim_end_s = ctx.config.loop_trim_end_s(track.model)  # set by the model that made the track
        guide = track.guide
        beats_per_bar = guide.beats_per_bar if guide else settings.beats_per_bar
        try:
            cut = LoopCut(guide.start_s, guide.loop_s, guide.bars, guide.loop_s / guide.bars, False) if guide else plan_cut(
                len(data),
                sr,
                bpm=track.requested_bpm,
                beats_per_bar=settings.beats_per_bar,
                trim_start_s=settings.trim_start_s,
                trim_end_s=trim_end_s,
                crossfade_s=settings.crossfade_s,
                snap_window_s=settings.snap_window_s,
                beat_times=beats,
            )
            loop = apply_cut(data, sr, cut, settings.crossfade_s)
        except LoopError as e:
            raise PipelineError(f"Chapter {chapter.number}: {e}") from e
        loop_wav = write_wav(loop, sr, subtype)
        write_bytes_atomic(wav_path, loop_wav)
        kept = _melody_kept(ctx, chapter.number, guide, loop_wav) if guide else None
        info = LoopInfo(
            chapter=chapter.number,
            source=str(s5_generate.paths(ctx, chapter.number)[0].relative_to(ctx.run_dir).as_posix()),
            bpm=track.requested_bpm,
            detected_bpm=round(fold_tempo(detected, track.requested_bpm), 1),
            beats_per_bar=beats_per_bar,
            bars=cut.bars,
            start_s=round(cut.start_s, 3),
            duration_s=round(cut.duration_s, 3),
            crossfade_s=settings.crossfade_s,
            trim_end_s=trim_end_s,
            snapped_to_beat=cut.snapped_to_beat,
            sample_rate=sr,
            channels=data.shape[1],
            melody_heard=round(kept.heard, 2) if kept else None,
            melody_chance=round(kept.chance, 2) if kept else None,
        )
        write_text_atomic(meta_path, info.model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=outputs, run=run)
