"""The measure of a melody in a track, the solo tracks and the stereo guide of a chapter."""

import io

import numpy as np
import pytest
import soundfile as sf

from trame.looping import write_wav
from trame.synth import SAMPLE_RATE, render
from trame.theme_guide import (
    GAP_S,
    _reverb,
    _spread,
    assemble,
    chapter_passages,
    chroma_similarity,
    cut_take,
    cycle_beats,
    guide_score,
    guide_shape,
    is_synthetic,
    melody_kept,
    plan_solos,
    render_seconds,
    score_takes,
    seat,
    spectrum,
    width,
)
from trame.themes import chapter_score
from tests.test_themes import CHAPTER

PALETTE = ["solo cello", "harp", "muted strings", "warm synth pad"]


def played(score) -> bytes:
    return write_wav(render(score), SAMPLE_RATE, "PCM_16")


@pytest.fixture
def settings(config):
    return config.themes.model_copy(update={"solo_track_s": 45.0, "min_loop_s": 40.0})


def test_a_melody_is_found_only_where_it_is():
    score = guide_score(CHAPTER, 2, pause_bars=1)
    assert score.beats == 2 * chapter_score(CHAPTER, pause_bars=1).beats
    other = CHAPTER.model_copy(deep=True)
    for v in other.variations:
        v.notes = v.notes[2:3] + v.notes[:2] + v.notes[3:]
    same, foreign = (spectrum(played(s)) for s in (score, guide_score(other, 2, pause_bars=1)))
    assert melody_kept(same, score).excess > 0.9 > 0.6 > melody_kept(foreign, score).excess
    assert chroma_similarity(same, same) > 0.97 and chroma_similarity(same, foreign) < 0.95


def test_a_melody_out_of_phase_between_the_sides_is_heard():
    # Seen in A Christmas Carol, chapter 3: a wide track lost notes in a mono mix, not to the ear.
    score = guide_score(CHAPTER, 1, pause_bars=1)
    mono = render(score)
    wide = write_wav(np.stack([mono, -mono], axis=1), SAMPLE_RATE, "PCM_16")
    assert melody_kept(spectrum(wide), score).heard == melody_kept(spectrum(played(score)), score).heard > 0.9


def test_passages_cover_the_cycle_of_the_chapter():
    lines = chapter_passages(CHAPTER, 1)
    assert [(p.melody, p.part, p.instrument, p.start_s, p.length_s) for p in lines] == [
        ("london", "lead", "harp", 0, 8), ("london", "backing", "muted strings", 0, 12),
        ("ebenezer_scrooge", "lead", "solo cello", 12, 8), ("ebenezer_scrooge", "backing", "muted strings", 12, 12),
    ]  # fmt: skip
    assert cycle_beats(CHAPTER, 1) == 24
    # Same notes in both melodies of this fixture: the strings play one passage for both.
    assert lines[1].key == lines[3].key and lines[0].key != lines[2].key


def test_solo_tracks_group_an_instrument_and_repeat_it(settings):
    lines = chapter_passages(CHAPTER, 1)
    plans = {p.instrument: p for p in plan_solos(lines, settings)}
    assert set(plans) == {"harp", "muted strings", "solo cello"}
    harp, strings = plans["harp"], plans["muted strings"]
    assert (harp.takes, harp.length_s) == (4, 4 * (8 + GAP_S))
    assert [(take, at) for take, _, at in harp.placed()] == [(i, i * (8 + GAP_S)) for i in range(4)]
    assert len(strings.passages) == 2 and strings.takes == 2  # at least two takes, even if longer than asked
    split = plan_solos(lines, settings.model_copy(update={"solo_max_s": 50.0}))
    assert [p.instrument for p in split].count("muted strings") == 2


def test_takes_are_scored_and_cut(settings):
    plan = plan_solos(chapter_passages(CHAPTER, 1)[:1], settings)[0]
    data, sr = sf.read(io.BytesIO(plan.audio()))
    data[: round(10 * sr)] = 0  # the first take is lost
    scores = score_takes(plan, write_wav(data, sr, "PCM_16"))
    assert scores[0].heard < 0.5 and all(s.heard == 1 and s.harmony > 0.9 for s in scores[1:])
    take = cut_take(plan.audio(), scores[1].start_s, 8)
    assert len(take) == round((8 + GAP_S) * SAMPLE_RATE) and take[0] == take[-1] == 0


def test_the_guide_repeats_exactly_so_that_the_loop_closes(settings):
    lines = [(p, render_seconds(list(p.notes), p.length_s)) for p in chapter_passages(CHAPTER, 1)]
    shape = guide_shape(24.0, min_loop_s=settings.min_loop_s, before_s=4.0, after_s=9.5)
    assert (shape.cycles, shape.loop_s, shape.duration_s) == (2, 48, 61.5)
    data, sr = sf.read(io.BytesIO(assemble(lines, shape, PALETTE)))
    assert data.shape == (round(61.5 * sr), 2) and np.abs(data).max() == pytest.approx(0.8, abs=0.01)
    a, b = data[4 * sr + sr : 9 * sr], data[(4 + 24) * sr + sr : (9 + 24) * sr]
    assert np.abs(a - b).max() < 0.02  # one cycle later, the same music
    assert width(data) == pytest.approx(0.75, abs=0.02)
    loop = write_wav(data[4 * sr : 52 * sr], sr, "PCM_16")
    assert melody_kept(spectrum(loop), guide_score(CHAPTER, 2, pause_bars=1)).heard > 0.9


def test_the_reverb_leaves_held_bass_notes_alone():
    # Seen in A Christmas Carol, chapter 3: the reverb made a low drone louder than the motif above it.
    def added(pitch):
        t = np.arange(5 * SAMPLE_RATE) / SAMPLE_RATE
        tone = np.sin(2 * np.pi * 440 * 2 ** ((pitch - 69) / 12) * t)
        wet = _reverb(np.stack([tone, tone], axis=1))[2 * SAMPLE_RATE :]
        return np.sqrt(np.mean(wet**2)) / np.sqrt(0.5)

    assert max(added(p) for p in range(36, 49)) < 0.6
    assert np.mean([added(p) for p in range(69, 81)]) > 0.6  # the melody still gets its room


def test_the_spread_widens_without_changing_levels():
    def tone(pitch):
        wave = np.sin(2 * np.pi * 440 * 2 ** ((pitch - 69) / 12) * np.arange(3 * SAMPLE_RATE) / SAMPLE_RATE)
        out = _spread(np.stack([wave, wave], axis=1), 110, 0)[SAMPLE_RATE : 2 * SAMPLE_RATE]
        rms = np.sqrt(np.mean(out**2, axis=0))
        return rms / np.sqrt(0.5), np.sqrt(np.mean((out[:, 0] - out[:, 1]) ** 2)) / np.sqrt(np.mean(out.sum(axis=1) ** 2))

    levels, widths = zip(*(tone(p) for p in range(60, 97, 3)))
    assert np.allclose(levels, 1, atol=0.02)
    assert np.mean(widths) > 0.3 and max(widths) < 1.6  # wide, and the middle never vanishes
    assert tone(40)[1] < 0.02  # the lows stay in the middle

    noise = np.random.default_rng(1).standard_normal((300_000, 2))  # several blocks
    assert np.allclose(_spread(noise, 0, 0), noise)


def test_seats_and_synthetic_instruments():
    assert is_synthetic("warm synth pad") and not is_synthetic("felt piano")
    assert seat("solo cello", PALETTE) < 0 < seat("harp", PALETTE)
    assert seat("muted strings", PALETTE) == seat("warm synth pad", PALETTE) == seat("tuba", PALETTE) == 0
