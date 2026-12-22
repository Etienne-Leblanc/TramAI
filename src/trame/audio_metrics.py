"""Automatic measurements on generated audio (plan, section 7)."""

from __future__ import annotations

import io

import librosa
import numpy as np
import soundfile as sf
from pydantic import BaseModel


class AudioMetrics(BaseModel):
    duration_s: float
    sample_rate: int
    channels: int
    detected_bpm: float


def measure(audio: bytes) -> AudioMetrics:
    data, sr = sf.read(io.BytesIO(audio), always_2d=True, dtype="float32")
    mono = data.mean(axis=1)
    tempo, _ = librosa.beat.beat_track(y=mono, sr=sr)
    return AudioMetrics(
        duration_s=len(mono) / sr,
        sample_rate=sr,
        channels=data.shape[1],
        detected_bpm=float(np.atleast_1d(tempo)[0]),
    )
