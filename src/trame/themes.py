"""Melodic themes in symbolic form: scale degrees set in a key, a mode and a tempo.

Claude writes each melody as scale degrees (step 4c), then rewrites it for each
chapter (step 4d). Here the code turns them into notes: the same degrees in
D minor or in D major keep the contour and rhythm of the melody, chromatic
alterations and chords colour it, and the accompaniment pattern gives it a style.
It also measures how much of a melody is left in a variation.

No audio here: see midi.py for the MIDI file and synth.py for the preview.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal

from trame.schemas import Accompaniment, Articulation, ChapterVariations, Chord, Melody, MelodyNote

_TONICS = {
    "C": 0, "C-sharp": 1, "D-flat": 1, "D": 2, "E-flat": 3, "E": 4, "F": 5, "F-sharp": 6,
    "G": 7, "G-sharp": 8, "A-flat": 8, "A": 9, "B-flat": 10, "B": 11,
}  # fmt: skip
_MODES = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10)}  # minor: natural

_QUALITIES = {  # semitones above the root; "diatonic" depends on the scale
    "major": (0, 4, 7), "minor": (0, 3, 7), "diminished": (0, 3, 6), "augmented": (0, 4, 8),
    "sus2": (0, 2, 7), "sus4": (0, 5, 7), "open_fifth": (0, 7), "added_ninth": (0, 2, 4, 7),
    "major_seventh": (0, 4, 7, 11), "minor_seventh": (0, 3, 7, 10), "dominant_seventh": (0, 4, 7, 10),
    "half_diminished": (0, 3, 6, 10), "minor_major_seventh": (0, 3, 7, 11),
}  # fmt: skip

_BASS_FLOOR = 36  # bass notes between C2 and B2
_CHORD_FLOOR = 48  # chord notes between C3 and B3, just below the melody

_MELODY_VELOCITY = 96
_HELD_VELOCITY = 50  # chords that sound all the time
_MOVING_VELOCITY = 62  # single or short notes, softer to the ear at the same velocity

# Share of its written length that a melody note really sounds.
_SOUNDING = {"legato": 1.0, "tenuto": 0.95, "detached": 0.7, "staccato": 0.4}

DEFAULT_ACCOMPANIMENT = Accompaniment(pattern="sustained", instrument="warm synth pad")


@dataclass(frozen=True)
class NoteEvent:
    start: float  # in beats from the beginning of the score
    beats: float
    pitch: int  # MIDI number, 60 = middle C
    velocity: int
    instrument: str
    role: Literal["melody", "accompaniment"]


@dataclass(frozen=True)
class Score:
    title: str
    key: str
    bpm: float
    beats_per_bar: int
    beats: float  # total length, rests included
    notes: tuple[NoteEvent, ...]

    @property
    def duration_s(self) -> float:
        return self.beats * 60 / self.bpm


# --- Pitches ------------------------------------------------------------------------


def parse_key(key: str) -> tuple[int, tuple[int, ...]]:
    """'F-sharp minor' -> (6, semitones of the minor scale)."""
    tonic, mode = key.rsplit(" ", 1)
    return _TONICS[tonic], _MODES[mode]


def degree_pitch(key: str, degree: int, octave: int = 0) -> int:
    """MIDI number of a scale degree. The tonic of octave 0 lies between G3 (55) and F-sharp 4 (66)."""
    tonic, scale = parse_key(key)
    base = tonic + (60 if tonic <= 6 else 48)
    steps, index = divmod(degree - 1, 7)
    return base + scale[index] + 12 * (octave + steps)


def chord_pitches(chord: Chord, key: str) -> tuple[int, list[int]]:
    """The bass note, and the chord in close position just under the melody."""
    root = degree_pitch(key, chord.degree) + chord.alter
    if chord.quality == "diatonic":
        tones = [degree_pitch(key, chord.degree + step) + chord.alter for step in (0, 2, 4)]
    else:
        tones = [root + interval for interval in _QUALITIES[chord.quality]]
    bass = degree_pitch(key, chord.bass) if chord.bass else root
    return _BASS_FLOOR + (bass - _BASS_FLOOR) % 12, sorted(_CHORD_FLOOR + (t - _CHORD_FLOOR) % 12 for t in tones)


# --- Registers --------------------------------------------------------------------------

# Lowest and highest sounding notes. The first name found in the instrument's wins: "bass
# clarinet" comes before "clarinet". An instrument that is not here plays any note.
_RANGES = {
    "double bass": (28, 67), "contrabass": (28, 67), "strings": (28, 100), "viola": (48, 88), "violin": (55, 100),
    "cello": (36, 81), "alto flute": (55, 91), "bass flute": (48, 84), "flute": (60, 96), "piccolo": (74, 108),
    "oboe": (58, 91), "english horn": (52, 81), "cor anglais": (52, 81), "bass clarinet": (37, 77),
    "clarinet": (50, 94), "bassoon": (34, 75), "horn": (34, 77), "trumpet": (52, 82), "trombone": (40, 72),
    "celesta": (60, 108), "glockenspiel": (79, 108), "music box": (60, 96), "vibraphone": (53, 89),
    "marimba": (45, 96), "harpsichord": (29, 89), "harp": (24, 103), "piano": (21, 108), "guitar": (40, 83),
}  # fmt: skip


def instrument_range(instrument: str) -> tuple[int, int]:
    name = instrument.lower()
    return next((notes for known, notes in _RANGES.items() if known in name), (0, 127))


def _in_range(events: list[NoteEvent]) -> list[NoteEvent]:
    """A melody moved by whole octaves, as little as possible, to where its instrument can play it."""
    if not events:
        return events
    low, high = instrument_range(events[0].instrument)

    def cost(octaves: int) -> tuple[int, int]:
        return sum(not low <= e.pitch + 12 * octaves <= high for e in events), abs(octaves)

    best = min(range(-4, 5), key=cost)
    return [replace(e, pitch=e.pitch + 12 * best) for e in events] if best else events


def _fold(pitch: int, instrument: str) -> int:
    """A chord note moved alone, to stay close to the others under the melody."""
    low, high = instrument_range(instrument)
    if pitch < low:
        return pitch + 12 * math.ceil((low - pitch) / 12)
    return pitch - 12 * math.ceil((pitch - high) / 12) if pitch > high else pitch


# --- Melody and accompaniment ---------------------------------------------------------


def melody_notes(
    notes: list[MelodyNote], key: str, instrument: str, *, start: float = 0, articulation: Articulation = "legato"
) -> list[NoteEvent]:
    events, at = [], start
    for note in notes:
        if note.degree:
            pitch = degree_pitch(key, note.degree, note.octave) + note.alter
            sounding = note.beats * _SOUNDING[articulation]
            events.append(NoteEvent(at, sounding, pitch, _MELODY_VELOCITY, instrument, "melody"))
        at += note.beats
    return _in_range(events)


def accompaniment_notes(
    accompaniment: Accompaniment, chords: list[Chord], melody: list[NoteEvent], key: str, *, start: float = 0
) -> list[NoteEvent]:
    """The harmony played in one of the accompaniment patterns."""
    pattern, events = accompaniment.pattern, []

    def play(at: float, beats: float, pitches: list[int], velocity: int = _MOVING_VELOCITY) -> None:
        playable = dict.fromkeys(_fold(p, accompaniment.instrument) for p in pitches)
        events.extend(NoteEvent(at, beats, p, velocity, accompaniment.instrument, "accompaniment") for p in playable)

    total = sum(c.beats for c in chords)
    if pattern == "none":
        return []
    if pattern == "drone":  # the tonic and its fifth, whatever the chords
        play(start, total, [_BASS_FLOOR + (degree_pitch(key, d) - _BASS_FLOOR) % 12 for d in (1, 5)], _HELD_VELOCITY)
        return events

    at = start
    for chord in chords:
        bass, voiced = chord_pitches(chord, key)
        end = at + chord.beats
        if pattern == "sustained":
            play(at, chord.beats, [bass, *voiced], _HELD_VELOCITY)
        elif pattern == "hymn":  # block chords that move with the melody
            onsets = [n.start for n in melody if at <= n.start < end]
            onsets = sorted({at, *onsets})
            for onset, following in zip(onsets, [*onsets[1:], end]):
                play(onset, following - onset, [bass, *voiced], _HELD_VELOCITY)
        elif pattern == "arpeggio":  # eighth notes rolling up and down over a held bass
            play(at, chord.beats, [bass], _HELD_VELOCITY)
            rising = [*voiced, voiced[0] + 12]
            wave = rising + rising[-2:0:-1]
            for i in range(round(chord.beats * 2)):
                play(at + i / 2, 0.5, [wave[i % len(wave)]])
        elif pattern == "pulse":  # one soft chord per beat
            for i in range(round(chord.beats)):
                play(at + i, 0.8, [bass, *voiced] if i == 0 else voiced, _HELD_VELOCITY)
        elif pattern == "staccato":  # light: bass, then short chords
            for i in range(round(chord.beats)):
                play(at + i, 0.35, [bass] if i == 0 else voiced)
        elif pattern == "ostinato":  # insistent low eighth notes under held chords
            play(at, chord.beats, voiced, _HELD_VELOCITY - 10)
            for i in range(round(chord.beats * 2)):
                play(at + i / 2, 0.45, [bass + (0, 7, 12, 7)[i % 4]])
        elif pattern == "tremolo":  # a quiet shiver between the notes of the chord
            play(at, chord.beats, [bass], _HELD_VELOCITY)
            for i in range(round(chord.beats * 4)):
                play(at + i / 4, 0.25, voiced[i % 2 :: 2], _HELD_VELOCITY)
        at = end
    return events


def melody_score(melody: Melody, *, title: str, instrument: str, key: str, bpm: float, beats_per_bar: int) -> Score:
    """An original melody as written, over held chords."""
    lead = melody_notes(melody.notes, key, instrument)
    backing = accompaniment_notes(DEFAULT_ACCOMPANIMENT, melody.chords, lead, key)
    return Score(title, key, bpm, beats_per_bar, sum(c.beats for c in melody.chords), (*lead, *backing))


def chapter_score(chapter: ChapterVariations, *, pause_bars: int, only: str | None = None) -> Score:
    """Sketch of a chapter: its variations one after the other (or `only` one of them).

    After each variation, its last chord is held for `pause_bars` bars, so that
    the melodies stay distinct and the sketch breathes.
    """
    events: list[NoteEvent] = []
    at = 0.0
    for v in chapter.variations:
        if only not in (None, v.melody):
            continue
        lead = melody_notes(v.notes, chapter.key, v.instrument, start=at, articulation=v.articulation)
        events += lead + accompaniment_notes(v.accompaniment, v.chords, lead, chapter.key, start=at)
        at += sum(c.beats for c in v.chords)
        if pause_bars:
            held = v.chords[-1].model_copy(update={"beats": pause_bars * chapter.beats_per_bar})
            backing = Accompaniment(pattern="sustained", instrument=v.accompaniment.instrument)
            events += accompaniment_notes(backing, [held], [], chapter.key, start=at)
            at += held.beats
    return Score(f"Chapter {chapter.chapter}", chapter.key, chapter.tempo_bpm, chapter.beats_per_bar, at, tuple(events))


# --- What is left of a melody in a variation --------------------------------------------


def _steps(notes: list[MelodyNote]) -> list[int]:
    """Diatonic heights of the notes. Alterations are ignored: they colour a note, they do not move it."""
    return [n.degree + 7 * n.octave for n in notes if n.degree]


def _onset_gaps(notes: list[MelodyNote]) -> list[float]:
    """Beats from each note to the next one. A note cut short by a rest keeps its place in the rhythm."""
    gaps: list[float] = []
    for note in notes:
        if note.degree:
            gaps.append(note.beats)
        elif gaps:
            gaps[-1] += note.beats
    return gaps


_HEAD_NOTES = 5  # the opening that fragments quote


def _alignment(a: list[tuple[int, float]], b: list[tuple[int, float]]) -> float:
    """How well one line of (height, length) follows the other, up to 1, at one given transposition.

    The shorter line is laid along the longer one, starting and ending anywhere in it.
    A note at the right height is worth 0.7, and 0.3 more with the right length; a wrong
    note or a missing one costs. Notes added in between (ornaments) cost less.
    """
    if len(a) > len(b):
        a, b = b, a
    row = [0.0] * (len(b) + 1)
    for i, (height, length) in enumerate(a, 1):
        diagonal, row[0] = row[0], -0.3 * i
        for j, (other_height, other_length) in enumerate(b, 1):
            distance = abs(height - other_height)
            match = (0.7 if distance == 0 else 0.0 if distance == 1 else -0.4) + (0.3 if length == other_length else 0)
            diagonal, row[j] = row[j], max(diagonal + match, row[j] - 0.3, row[j - 1] - 0.15)
    return max(row) / len(a)


def _likeness(original: list[tuple[int, float]], variation: list[tuple[int, float]]) -> float:
    """Best alignment at any transposition, with lengths as written, twice shorter or twice longer."""
    return max(
        _alignment([(height + shift, length * scale) for height, length in original], variation)
        for shift in range(-9, 10)
        for scale in (0.5, 1, 2)
    )


@dataclass(frozen=True)
class Identity:
    """How much of a melody is left in its variation, from 0 to 1."""

    whole: float  # the melody as a whole
    head: float  # its opening alone, wherever it is quoted


def opening_likeness(a: list[MelodyNote], b: list[MelodyNote]) -> float:
    """How alike two melodies begin. For a short motif against a long theme, in which it would fit somewhere by chance."""
    line, other = (list(zip(_steps(notes), _onset_gaps(notes)))[:_HEAD_NOTES] for notes in (a, b))
    return round(max(_likeness(line, other), 0), 2) if line and other else 0


def identity(original: list[MelodyNote], variation: list[MelodyNote], *, inverted: bool = False) -> Identity:
    """What the ear can hold on to: the contour first, then the rhythm. Mode and alterations do not count.

    Calibrated on random melodies: 99% of faithful variations (ornaments, moved notes, new
    lengths) score 0.5 or more on the whole, against 9% of unrelated melodies for short motifs
    and none for eight bars. `inverted`: also accept the contour upside down.
    """
    line = list(zip(_steps(original), _onset_gaps(original)))
    other = list(zip(_steps(variation), _onset_gaps(variation)))
    if not line or not other:
        return Identity(0, 0)
    sources = [line, [(-height, length) for height, length in line]] if inverted else [line]
    whole = max(_likeness(source, other) for source in sources)
    head = max(_likeness(source[:_HEAD_NOTES], other) for source in sources)
    return Identity(round(max(whole, 0), 2), round(max(head, 0), 2))


# --- Checks the schema cannot express ----------------------------------------------------

_MIN_NOTES = 3


def fill_bars(
    notes: list[MelodyNote], chords: list[Chord], beats_per_bar: int
) -> tuple[list[MelodyNote], list[Chord]]:
    """Make the notes and the chords end together on a bar line, when they miss it by less than a bar.

    Models miscount beats more often than they write a wrong melody. Only the end moves:
    a rest is added, or the last note, rest or chords change length. Anything further off
    is returned as it is, for melody_problems to report.
    """
    in_notes, in_chords = sum(n.beats for n in notes), sum(c.beats for c in chords)
    too_long = in_notes - in_chords
    end = in_chords
    if in_chords % beats_per_bar or not -beats_per_bar < too_long < min(beats_per_bar, notes[-1].beats):
        end = math.ceil(in_notes / beats_per_bar) * beats_per_bar
    if abs(end - in_chords) >= beats_per_bar or any(x.beats <= 0 for x in [*notes, *chords]):
        return notes, chords

    notes, chords = list(notes), list(chords)
    if end > in_notes:
        notes.append(MelodyNote(degree=0, octave=0, alter=0, beats=end - in_notes))
    elif end < in_notes:
        notes[-1] = notes[-1].model_copy(update={"beats": notes[-1].beats - (in_notes - end)})
    while in_chords - chords[-1].beats >= end:
        in_chords -= chords.pop().beats
    chords[-1] = chords[-1].model_copy(update={"beats": chords[-1].beats + end - in_chords})
    return notes, chords


def melody_problems(
    name: str,
    notes: list[MelodyNote],
    chords: list[Chord],
    *,
    min_bars: int,
    max_bars: int,
    beats_per_bar: int,
    shortest: float,
    max_span: int,
) -> list[str]:
    """`shortest`: every length is a multiple of it. `max_span`: in scale steps, 7 = an octave."""
    problems = []
    if any(n.beats <= 0 or n.beats % shortest for n in notes):
        problems.append(f"{name}: every note length must be a positive multiple of {shortest:g} beat")
    if any(c.beats <= 0 or c.beats % 1 for c in chords):
        problems.append(f"{name}: every chord length must be a whole number of beats")
    in_notes, in_chords = sum(n.beats for n in notes), sum(c.beats for c in chords)
    if in_notes != in_chords:
        problems.append(f"{name}: the notes last {in_notes:g} beats but the chords last {in_chords:g}")
    bars = in_chords / beats_per_bar
    if bars % 1 or not min_bars <= bars <= max_bars:
        expected = str(min_bars) if min_bars == max_bars else f"{min_bars} to {max_bars}"
        problems.append(
            f"{name}: the chords last {in_chords:g} beats, that is {bars:g} bars of {beats_per_bar}; "
            f"expected {expected} whole bars"
        )
    steps = _steps(notes)
    if len(steps) < _MIN_NOTES:
        problems.append(f"{name}: at least {_MIN_NOTES} notes are needed to recognise a melody")
    elif max(steps) - min(steps) > max_span:
        problems.append(f"{name}: its range covers {max(steps) - min(steps)} scale steps, at most {max_span}")
    return problems
