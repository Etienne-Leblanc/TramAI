"""Simple additive synthesizer: turns a Score into audio, with numpy only.

It is a preview to judge the melodies by ear and, later, the guide track given
to the audio model. The timbre is plain on purpose: the audio model brings the
real instruments.
"""

from __future__ import annotations

import numpy as np

from trame.themes import Score

SAMPLE_RATE = 44100
_TAIL_S = 2.0  # room for the last notes to die away
_PEAK = 0.7
_HARMONICS = 8

# Instruments whose notes die away by themselves; every other one is sustained.
_STRUCK = ("piano", "celesta", "harp", "guitar", "lute", "bell", "glockenspiel", "vibraphone", "marimba", "music box",
           "pizzicato", "harpsichord")  # fmt: skip


def is_struck(instrument: str) -> bool:
    name = instrument.lower()
    return any(word in name for word in _STRUCK)


def _envelope(n: int, held: int, sr: int, *, attack_s: float, release_s: float, decay_s: float | None) -> np.ndarray:
    """Rise, hold (or exponential decay), then release once the note is over."""
    t = np.arange(n) / sr
    envelope = np.minimum(1.0, t / attack_s)
    if decay_s is not None:
        envelope *= np.exp(-t / decay_s)
    after = np.maximum(0.0, t - held / sr)
    return envelope * np.exp(-after / (release_s / 4))


def _tone(pitch: int, n: int, sr: int, rolloff: float) -> np.ndarray:
    frequency = 440.0 * 2 ** ((pitch - 69) / 12)
    phase = 2 * np.pi * frequency * np.arange(n) / sr
    # sin(kx) = 2 cos(x) sin((k-1)x) - sin((k-2)x): far cheaper than one sine per harmonic.
    twice_cos, before, harmonic = 2 * np.cos(phase), np.zeros(n), np.sin(phase)
    wave = harmonic.copy()
    for k in range(2, _HARMONICS + 1):
        if k * frequency >= sr / 2:
            break
        before, harmonic = harmonic, twice_cos * harmonic - before
        wave += harmonic / k**rolloff
    return wave


def render(score: Score, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Mono audio of the score, followed by a short tail."""
    seconds_per_beat = 60 / score.bpm
    out = np.zeros(round((score.duration_s + _TAIL_S) * sr))
    for note in score.notes:
        start = round(note.start * seconds_per_beat * sr)
        held_s = note.beats * seconds_per_beat
        held = round(held_s * sr)
        backing = note.role == "accompaniment"
        if is_struck(note.instrument):
            shape, rolloff, release_s = {"attack_s": 0.005, "decay_s": 1.6}, 2.4 if backing else 2.0, 1.0
        else:  # a short note speaks faster and stops sooner
            attack_s, release_s = (min(0.4, held_s / 4), 1.2) if backing else (min(0.08, held_s / 4), 0.4)
            shape, rolloff = {"attack_s": attack_s, "decay_s": None}, 2.5 if backing else 1.6
            release_s = min(release_s, held_s)
        n = min(held + round(release_s * sr), len(out) - start)
        level = (note.velocity / 127) ** 2
        out[start : start + n] += level * _tone(note.pitch, n, sr, rolloff) * _envelope(
            n, held, sr, release_s=release_s, **shape
        )
    peak = np.abs(out).max()
    return out * (_PEAK / peak) if peak > 0 else out
