"""A chapter's melodies as an audio guide for the music model, and what is left of them in its answer.

The model keeps a melody when it starts from an audio guide with little noise, but then
it also keeps the timbre of the guide. So each line is first replayed by one instrument
alone (step 4e), then the best takes are assembled into the stereo guide of the chapter.
"""

from __future__ import annotations

import hashlib
import io
import math
from dataclasses import dataclass, replace

import librosa
import numpy as np
import soundfile as sf

from trame.config import ThemesConfig
from trame.looping import write_wav
from trame.schemas import Accompaniment, ChapterVariations
from trame.synth import SAMPLE_RATE, render
from trame.themes import NoteEvent, Score, accompaniment_notes, chapter_score, melody_notes

GAP_S = 2.5  # silence after each passage of a solo track, for its last note to ring
MIN_TAKES = 2

_SR = 22050  # enough for the pitches of a melody
_HOP = 512
_LOWEST = 36  # C2
_PITCHES = 60
_SHORTEST_S = 0.4  # shorter notes blur into their neighbours


# --- What is left of a melody in a track ------------------------------------------------


@dataclass(frozen=True)
class Spectrum:
    """Energy per semitone over time."""

    energy: np.ndarray  # (pitch - _LOWEST, frame)

    @property
    def duration_s(self) -> float:
        return self.energy.shape[1] * _HOP / _SR

    def part(self, start_s: float, end_s: float) -> Spectrum:
        return Spectrum(self.energy[:, int(start_s * _SR / _HOP) : int(end_s * _SR / _HOP)])


def spectrum(audio: bytes) -> Spectrum:
    """The energies of the sides are added: mixed to mono first, a wide track would lose the
    notes that its two sides play out of phase."""
    data, sr = sf.read(io.BytesIO(audio), always_2d=True, dtype="float32")
    if (data == data[:, :1]).all():
        data = data[:, :1]
    low, power = librosa.midi_to_hz(_LOWEST), 0.0
    for side in data.T:
        side = librosa.resample(side, orig_sr=sr, target_sr=_SR)
        power = power + np.abs(librosa.cqt(side, sr=_SR, hop_length=_HOP, fmin=low, n_bins=_PITCHES)) ** 2
    return Spectrum(np.sqrt(power))


def notes_heard(found: Spectrum, notes: list[NoteEvent], shift_s: float = 0.0) -> float:
    """Share of the notes (in seconds) that are the strongest pitch within half an octave, while they last."""
    usable = [n for n in notes if n.start + n.beats <= found.duration_s and 6 <= n.pitch - _LOWEST < _PITCHES - 6]
    usable = [n for n in usable if n.beats >= _SHORTEST_S] or usable
    if not usable:
        return 0.0
    hits = 0
    for n in usable:
        start = (n.start + shift_s) % max(found.duration_s - n.beats, _HOP / _SR)
        frames = slice(int((start + min(0.1, n.beats / 3)) * _SR / _HOP), int((start + n.beats) * _SR / _HOP) + 1)
        pitch = n.pitch - _LOWEST
        hits += int(np.argmax(found.energy[pitch - 6 : pitch + 7, frames].mean(axis=1))) == 6
    return hits / len(usable)


@dataclass(frozen=True)
class MelodyKept:
    heard: float  # share of the written notes that stand out in the audio, at their time and pitch
    chance: float  # the same count when the melody is looked for at wrong moments

    @property
    def excess(self) -> float:
        """0 = no better than chance, 1 = every note is there."""
        return (self.heard - self.chance) / (1 - self.chance) if self.chance < 1 else 0.0


def melody_kept(found: Spectrum, score: Score) -> MelodyKept:
    """The key and the chords alone make many notes right by luck: `chance` measures it on
    the same audio, with the melody moved in time."""
    notes = in_seconds([n for n in score.notes if n.role == "melody"], score.bpm)
    shifts = [k * 60 / score.bpm for k in (5, 7, 11, 13, 17, 19, 23, 29)]
    return MelodyKept(notes_heard(found, notes), float(np.mean([notes_heard(found, notes, s) for s in shifts])))


def chroma_similarity(a: Spectrum, b: Spectrum) -> float:
    """Mean correlation of the 12 pitch classes, frame by frame (1 = same notes at the same time)."""
    frames = min(a.energy.shape[1], b.energy.shape[1])

    def chroma(s: Spectrum) -> np.ndarray:
        folded = s.energy[:, :frames].reshape(-1, 12, frames).sum(axis=0)
        folded = folded - folded.mean(axis=0)
        return folded / (np.linalg.norm(folded, axis=0) + 1e-9)

    return float((chroma(a) * chroma(b)).sum(axis=0).mean())


# --- The lines of a chapter -------------------------------------------------------------


def in_seconds(notes: list[NoteEvent], bpm: float, at: float = 0.0) -> list[NoteEvent]:
    """The same notes with `start` and `beats` in seconds, from `at`: beats at 60 BPM."""
    return [replace(n, start=n.start * 60 / bpm + at, beats=n.beats * 60 / bpm) for n in notes]


def render_seconds(notes: list[NoteEvent], length_s: float) -> np.ndarray:
    return render(Score("", "C major", 60, 4, length_s, tuple(notes)))[: round(length_s * SAMPLE_RATE)]


@dataclass(frozen=True)
class Passage:
    """What one instrument plays for one melody of a chapter."""

    chapter: int
    melody: str
    part: str  # "lead" or "backing"
    instrument: str
    start_s: float  # in the cycle of the chapter
    length_s: float
    notes: tuple[NoteEvent, ...]  # in seconds from the start of the passage

    @property
    def key(self) -> str:
        """Changes with the notes: a take of an older version is never used."""
        text = f"{self.instrument}|{self.length_s:.3f}|" + "|".join(
            f"{n.start:.3f},{n.beats:.3f},{n.pitch}" for n in self.notes
        )
        return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def is_synthetic(instrument: str) -> bool:
    """A synth pad is played by our synth: no solo track to pay for."""
    return bool({"synth", "synthesizer", "pad"} & set(instrument.lower().split()))


def cycle_beats(chapter: ChapterVariations, pause_bars: int) -> float:
    return sum(sum(c.beats for c in v.chords) + pause_bars * chapter.beats_per_bar for v in chapter.variations)


def chapter_passages(chapter: ChapterVariations, pause_bars: int) -> list[Passage]:
    """Every line of the chapter's cycle, laid out as in themes.chapter_score."""
    found, at, second = [], 0.0, 60 / chapter.tempo_bpm
    for v in chapter.variations:
        beats, pause = sum(c.beats for c in v.chords), pause_bars * chapter.beats_per_bar
        lead = melody_notes(v.notes, chapter.key, v.instrument, articulation=v.articulation)
        backing = accompaniment_notes(v.accompaniment, v.chords, lead, chapter.key)
        if pause:
            held = Accompaniment(pattern="sustained", instrument=v.accompaniment.instrument)
            last = v.chords[-1].model_copy(update={"beats": pause})
            backing += accompaniment_notes(held, [last], [], chapter.key, start=beats)
        for part, instrument, notes, length in (
            ("lead", v.instrument, lead, beats),
            ("backing", v.accompaniment.instrument, backing, beats + pause),
        ):
            if notes:
                events = tuple(in_seconds(notes, chapter.tempo_bpm))
                found.append(Passage(chapter.chapter, v.melody, part, instrument, at * second, length * second, events))
        at += beats + pause
    return found


def guide_score(chapter: ChapterVariations, times: int, *, pause_bars: int) -> Score:
    """The sketch of the chapter, repeated: what the finished loop should play."""
    once = chapter_score(chapter, pause_bars=pause_bars)
    notes = tuple(replace(n, start=n.start + i * once.beats) for i in range(times) for n in once.notes)
    return replace(once, beats=once.beats * times, notes=notes)


# --- Solo tracks ------------------------------------------------------------------------


@dataclass(frozen=True)
class SoloPlan:
    """One paid track: the passages of one instrument, one after the other, played several times."""

    instrument: str
    passages: tuple[Passage, ...]
    takes: int

    @property
    def once_s(self) -> float:
        return sum(p.length_s + GAP_S for p in self.passages)

    @property
    def length_s(self) -> float:
        return round(self.once_s * self.takes, 2)

    def placed(self) -> list[tuple[int, Passage, float]]:
        """(take, passage, start in the track)."""
        found = []
        for take in range(self.takes):
            at = take * self.once_s
            for p in self.passages:
                found.append((take, p, at))
                at += p.length_s + GAP_S
        return found

    def audio(self) -> bytes:
        notes = [replace(n, start=n.start + at) for _, p, at in self.placed() for n in p.notes]
        return write_wav(render_seconds(notes, self.length_s), SAMPLE_RATE, "PCM_16")


def plan_solos(passages: list[Passage], settings: ThemesConfig) -> list[SoloPlan]:
    """As few tracks as possible: the price of a track does not depend on its length."""
    by_instrument: dict[str, list[list[Passage]]] = {}
    for p in passages:
        groups = by_instrument.setdefault(p.instrument, [[]])
        if groups[-1] and sum(q.length_s + GAP_S for q in [*groups[-1], p]) > settings.solo_max_s / MIN_TAKES:
            groups.append([])
        groups[-1].append(p)
    plans = []
    for instrument, groups in by_instrument.items():
        for group in groups:
            once_s = sum(p.length_s + GAP_S for p in group)
            plans.append(SoloPlan(instrument, tuple(group), max(MIN_TAKES, int(settings.solo_track_s // once_s))))
    return plans


@dataclass(frozen=True)
class TakeScore:
    take: int
    passage: Passage
    start_s: float
    heard: float | None  # notes of a melody; None for an accompaniment
    harmony: float


def score_takes(plan: SoloPlan, audio: bytes) -> list[TakeScore]:
    found, asked = spectrum(audio), spectrum(plan.audio())
    scores = []
    for take, p, at in plan.placed():
        notes = [replace(n, start=n.start + at) for n in p.notes]
        harmony = chroma_similarity(found.part(at, at + p.length_s), asked.part(at, at + p.length_s))
        heard = notes_heard(found, notes) if p.part == "lead" else None
        scores.append(TakeScore(take, p, at, heard, round(harmony, 2)))
    return scores


def cut_take(audio: bytes, start_s: float, length_s: float) -> np.ndarray:
    """Mono audio of a passage and its ringing, with soft edges."""
    data, sr = sf.read(io.BytesIO(audio), always_2d=True, dtype="float64")
    mono = data[round(start_s * sr) : round((start_s + length_s + GAP_S) * sr)].mean(axis=1)
    if sr != SAMPLE_RATE:
        mono = librosa.resample(mono, orig_sr=sr, target_sr=SAMPLE_RATE)
    return _soft_edges(mono)


def _soft_edges(mono: np.ndarray) -> np.ndarray:
    out = mono.copy()
    rise, fall = (min(round(s * SAMPLE_RATE), len(out)) for s in (0.02, 1.0))
    out[:rise] *= np.linspace(0, 1, rise)
    out[len(out) - fall :] *= np.linspace(1, 0, fall)
    return out


# --- The stereo guide of a chapter ------------------------------------------------------

_LEVELS = {"lead": 0.1, "backing": 0.035}  # RMS
_REVERB = {"lead": 0.3, "backing": 0.6}
_REVERB_LOW_CUT_HZ = 300
_SEATS = (-0.25, 0.3, 0.4, -0.4, 0.15, -0.15)  # from left (-1) to right (1), by order in the palette
_SPREAD = {"lead": 110, "backing": 180}  # largest phase difference between the sides, in degrees
_MONO_BELOW_HZ = 150
_WIDTH = 0.75  # sides / middle (RMS) of every guide: tracks made without a guide have 0.6 to 1.1
_MAX_WIDENING = 1.5  # a guide made of low notes stays narrower


def seat(instrument: str, palette: list[str]) -> float:
    """Sections and pads stay in the middle: their width comes from _spread and the reverb."""
    if is_synthetic(instrument) or instrument.lower().endswith("strings") or instrument not in palette:
        return 0.0
    return _SEATS[palette.index(instrument) % len(_SEATS)]


def _filter(stereo: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Convolution of each side with its own kernel, block by block: a whole track at once takes
    over a gigabyte."""
    size = 1 << 18
    step = size - len(kernel) + 1
    response = np.fft.rfft(kernel, size, axis=0)
    out = np.zeros((len(stereo) + size, 2))
    for at in range(0, len(stereo), step):
        block = np.fft.rfft(stereo[at : at + step], size, axis=0) * response
        out[at : at + size] += np.fft.irfft(block, size, axis=0)
    return out


def _spread(stereo: np.ndarray, degrees: float, seed: int) -> np.ndarray:
    """Wider: a phase difference between the sides, random from one third of an octave to the
    next. No level changes on either side, and the lows stay in the middle.

    The music model gives its track the width of the guide."""
    size = 1 << 15
    f = np.fft.rfftfreq(size, 1 / SAMPLE_RATE)
    knots = _MONO_BELOW_HZ * 2 ** (np.arange(24) / 3)
    turns = np.random.default_rng(seed).uniform(-1, 1, len(knots)) * np.radians(degrees)
    turns[0] = 0
    half = np.interp(np.log(np.maximum(f, 1)), np.log(knots), turns) / 2
    kernel = np.fft.irfft(np.stack([np.exp(1j * half), np.exp(-1j * half)], axis=1), size, axis=0)
    centred = np.roll(kernel, size // 2, axis=0)  # one side is early, the other late
    return _filter(stereo, centred)[size // 2 : size // 2 + len(stereo)]


def width(stereo: np.ndarray) -> float:
    """0 = mono, 1 = as much difference between the sides as common sound."""
    middle, side = stereo.sum(axis=1), stereo[:, 0] - stereo[:, 1]
    return float(np.sqrt(np.mean(side**2) / max(np.mean(middle**2), 1e-12)))


def _to_width(stereo: np.ndarray) -> np.ndarray:
    """The same middle, and sides brought to _WIDTH."""
    found = width(stereo)
    if not found:
        return stereo
    middle = stereo.mean(axis=1, keepdims=True)
    return middle + (stereo - middle) * min(_WIDTH / found, _MAX_WIDENING)


def _reverb(stereo: np.ndarray) -> np.ndarray:
    """A small warm room: decaying noise, different on each side, without its lows: they
    would make a held bass note louder than the melody above it."""
    t = np.arange(int(1.8 * SAMPLE_RATE)) / SAMPLE_RATE
    room = np.random.default_rng(3).standard_normal((len(t), 2))
    room = np.stack([np.convolve(side, np.ones(6) / 6, "same") for side in room.T], axis=1)
    room *= (np.exp(-t / 0.35) * np.minimum(t / 0.02, 1))[:, None]
    room /= np.sqrt((room**2).sum(axis=0))
    f = np.fft.rfftfreq(len(room), 1 / SAMPLE_RATE)[:, None]
    low_cut = f**2 / (f**2 + _REVERB_LOW_CUT_HZ**2)
    room = np.fft.irfft(np.fft.rfft(room, axis=0) * low_cut, len(room), axis=0)
    return _filter(stereo, room)[: len(stereo)]


@dataclass(frozen=True)
class GuideShape:
    """The guide repeats the cycle; the loop is a whole number of cycles, with some music on each side."""

    cycle_s: float
    cycles: int
    start_s: float  # of the loop in the track
    duration_s: float  # of the track

    @property
    def loop_s(self) -> float:
        return self.cycle_s * self.cycles


def guide_shape(cycle_s: float, *, min_loop_s: float, before_s: float, after_s: float) -> GuideShape:
    cycles = max(1, math.ceil(min_loop_s / cycle_s - 1e-6))
    return GuideShape(cycle_s, cycles, before_s, round(before_s + cycles * cycle_s + after_s, 2))


def assemble(lines: list[tuple[Passage, np.ndarray]], shape: GuideShape, palette: list[str]) -> bytes:
    """Stereo WAV of the guide. `lines`: each passage with its audio (a take, or our synth)."""
    parts = {part: np.zeros((round(shape.duration_s * SAMPLE_RATE), 2)) for part in _LEVELS}
    for passage, mono in lines:
        loud = np.abs(mono) > 0.02 * np.abs(mono).max()
        if not loud.any():
            continue
        mono = mono * (_LEVELS[passage.part] / np.sqrt(np.mean(mono[loud] ** 2)))
        side = seat(passage.instrument, palette)
        stereo = np.stack([mono * math.sqrt(1 - side), mono * math.sqrt(1 + side)], axis=1)
        for i in range(-math.ceil(shape.start_s / shape.cycle_s) - 1, shape.cycles + math.ceil(shape.duration_s / shape.cycle_s)):
            at = round((shape.start_s + i * shape.cycle_s + passage.start_s) * SAMPLE_RATE)
            track = parts[passage.part]
            first, last = max(at, 0), min(at + len(stereo), len(track))
            if first < last:
                track[first:last] += stereo[first - at : last - at]
    dry = sum(_spread(track, _SPREAD[part], seed) for seed, (part, track) in enumerate(parts.items()))
    out = _to_width(dry + _reverb(sum(track * _REVERB[part] for part, track in parts.items())))
    peak = np.abs(out).max()
    return write_wav(out * (0.8 / peak) if peak > 0 else out, SAMPLE_RATE, "PCM_16")
