"""Cut a generated track into a seamless loop (step 6): whole bars + constant-power crossfade."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import librosa
import numpy as np
import soundfile as sf


class LoopError(Exception):
    """The track cannot hold a loop with these settings."""


@dataclass(frozen=True)
class LoopCut:
    start_s: float
    duration_s: float
    bars: int
    bar_s: float
    snapped_to_beat: bool


def detect_beats(mono: np.ndarray, sr: int) -> tuple[float, np.ndarray]:
    """librosa tempo (often off by an octave on ambient music) and beat times in seconds."""
    tempo, beats = librosa.beat.beat_track(y=mono, sr=sr, units="time")
    return float(np.atleast_1d(tempo)[0]), np.asarray(beats, dtype=float)


def fold_tempo(detected: float, reference: float) -> float:
    """Bring a detected tempo to the octave of the reference (110 vs 68 → 55)."""
    if detected <= 0:
        return detected
    while detected > reference * 1.5:
        detected /= 2
    while detected < reference / 1.5:
        detected *= 2
    return detected


def plan_cut(
    n_samples: int,
    sr: int,
    *,
    bpm: float,
    beats_per_bar: int,
    trim_start_s: float,
    trim_end_s: float,
    crossfade_s: float,
    snap_window_s: float,
    beat_times: np.ndarray | None = None,
) -> LoopCut:
    """Where the loop starts and how many whole bars it holds."""
    bar_s = beats_per_bar * 60.0 / bpm
    start_s, snapped = trim_start_s, False
    if beat_times is not None and len(beat_times):
        nearest = float(beat_times[np.argmin(np.abs(beat_times - trim_start_s))])
        if abs(nearest - trim_start_s) <= snap_window_s:
            start_s, snapped = nearest, True
    # The crossfade borrows the audio that follows the loop's end.
    available_s = n_samples / sr - trim_end_s - start_s - crossfade_s
    bars = math.floor(available_s / bar_s) if available_s > 0 else 0
    if bars < 1:
        raise LoopError(
            f"Track of {n_samples / sr:.1f} s is too short for one bar of {bar_s:.2f} s "
            f"after trimming {trim_start_s} s + {trim_end_s} s and a {crossfade_s} s crossfade"
        )
    return LoopCut(start_s=start_s, duration_s=bars * bar_s, bars=bars, bar_s=bar_s, snapped_to_beat=snapped)


def apply_cut(data: np.ndarray, sr: int, cut: LoopCut, crossfade_s: float) -> np.ndarray:
    """The loop: `cut.duration_s` of audio whose head is crossfaded with what follows its end.

    Played on repeat, the last sample flows into the first one as it did in the
    original track. `data` has shape (samples, channels).
    """
    start = round(cut.start_s * sr)
    length = round(cut.duration_s * sr)
    fade = round(crossfade_s * sr)
    if start + length + fade > len(data):
        raise LoopError("The cut runs past the end of the track")
    head = data[start : start + length].copy()
    if fade:
        t = (np.arange(fade) + 0.5) / fade
        fade_in = np.sin(t * np.pi / 2)[:, None]
        fade_out = np.cos(t * np.pi / 2)[:, None]
        tail = data[start + length : start + length + fade]
        head[:fade] = head[:fade] * fade_in + tail * fade_out
    return head


def read_audio(audio: bytes) -> tuple[np.ndarray, int, str]:
    """(data of shape (samples, channels), sample rate, soundfile subtype)."""
    with sf.SoundFile(io.BytesIO(audio)) as f:
        subtype = f.subtype
    data, sr = sf.read(io.BytesIO(audio), always_2d=True, dtype="float64")
    return data, sr, subtype


def write_wav(data: np.ndarray, sr: int, subtype: str) -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, data, sr, format="WAV", subtype=subtype)
    return buffer.getvalue()
