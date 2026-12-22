"""Files to listen to the themes: MIDI scores and simple audio, written for free from steps 4c and 4d."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from trame.looping import write_wav
from trame.midi import score_to_midi
from trame.pipeline import RunContext, write_bytes_atomic
from trame.schemas import MAIN_THEME, ChapterVariations, Themes
from trame.steps import s1_segment, s4a_music_bible, s4c_themes, s4d_theme_variations
from trame.synth import SAMPLE_RATE, render
from trame.themes import Score, chapter_score, melody_score

PREVIEW_DIR = "themes"


def preview_dir(ctx: RunContext) -> Path:
    return ctx.run_dir / PREVIEW_DIR


def original_scores(ctx: RunContext, themes: Themes) -> dict[str, Score]:
    """Every melody as composed, in the home key and at the middle tempo of the bible."""
    bible = s4a_music_bible.load_music_bible(ctx)
    home = {
        "key": bible.home_key,
        "bpm": (bible.tempo_min_bpm + bible.tempo_max_bpm) / 2,
        "beats_per_bar": ctx.config.loop.beats_per_bar,
    }
    main = themes.main_theme
    scores = {MAIN_THEME: melody_score(main.melody, title="Main theme", instrument=main.instrument, **home)}
    for m in themes.motifs:
        scores[m.id] = melody_score(m.melody, title=m.name, instrument=m.instrument, **home)
    return scores


def write_previews(ctx: RunContext) -> list[Path]:
    """In runs/<book>/themes/, rewritten every time:

    - melody_<id>: a melody as composed;
    - chapter_NN: the variations of a chapter, one after the other;
    - evolution_<id> (audio only): a melody as composed, then each of its variations in order.
    """
    themes = s4c_themes.load_themes(ctx)
    chapters: list[ChapterVariations] = [
        s4d_theme_variations.load_variations(ctx, c.number)
        for c in s1_segment.load_index(ctx).chapters
        if s4d_theme_variations.variation_path(ctx, c.number).is_file()
    ]
    pause_bars = ctx.config.themes.pause_bars
    out = preview_dir(ctx)
    written: list[Path] = []

    def save(name: str, audio: np.ndarray, score: Score | None = None) -> None:
        wav = out / f"{name}.wav"
        write_bytes_atomic(wav, write_wav(audio, SAMPLE_RATE, "PCM_16"))
        written.append(wav)
        if score:
            write_bytes_atomic(wav.with_suffix(".mid"), score_to_midi(score))
            written.append(wav.with_suffix(".mid"))

    for melody_id, score in original_scores(ctx, themes).items():
        original = render(score, SAMPLE_RATE)
        save(f"melody_{melody_id}", original, score)
        heard_in = [c for c in chapters if any(v.melody == melody_id for v in c.variations)]
        if heard_in:
            takes = [render(chapter_score(c, pause_bars=0, only=melody_id), SAMPLE_RATE) for c in heard_in]
            save(f"evolution_{melody_id}", np.concatenate([original, *takes]))
    for chapter in chapters:
        score = chapter_score(chapter, pause_bars=pause_bars)
        save(f"chapter_{chapter.chapter:02d}", render(score, SAMPLE_RATE), score)

    for old in [*out.glob("*.wav"), *out.glob("*.mid")]:  # previews of melodies that no longer exist
        if old not in written:
            old.unlink()
    return written
