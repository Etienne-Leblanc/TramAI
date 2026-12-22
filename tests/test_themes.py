"""Symbolic themes: degrees, chords, accompaniments, identity, checks, MIDI file and audio preview."""

import io
from dataclasses import replace

import mido
import numpy as np
import pytest

from trame.midi import gm_program, score_to_midi
from trame.schemas import KEYS, Accompaniment, ChapterVariations, Chord, Melody, MelodyNote
from trame.synth import render
from trame.themes import (
    accompaniment_notes,
    chapter_score,
    chord_pitches,
    degree_pitch,
    fill_bars,
    identity,
    instrument_range,
    melody_notes,
    melody_problems,
    melody_score,
    parse_key,
)

PATTERNS = ["sustained", "hymn", "arpeggio", "pulse", "staccato", "ostinato", "tremolo", "drone"]


def notes(*items) -> list[MelodyNote]:
    """(degree, octave, beats) or (degree, octave, beats, alter)."""
    return [MelodyNote(degree=n[0], octave=n[1], beats=n[2], alter=n[3] if len(n) > 3 else 0) for n in items]


def chord(degree, beats=4, quality="diatonic", alter=0, bass=0) -> Chord:
    return Chord(degree=degree, alter=alter, quality=quality, bass=bass, beats=beats)


# Two bars of 4: tonic, third, fifth, the tonic above, then a rest.
CELL = notes((1, 0, 1), (3, 0, 1), (5, 0, 2), (1, 1, 3), (0, 0, 1))
MELODY = Melody(character="a rising arch", chords=[chord(1), chord(5)], notes=CELL)
# The main notes of a longer tune, for the identity measure.
TUNE = notes((1, 0, 1), (5, 0, 2), (4, 0, 1), (3, 0, 1), (2, 0, 1), (6, 0, 2), (5, 0, 4), (3, 0, 1), (4, 0, 1), (1, 0, 2))


def score_of(melody=MELODY, key="D minor", instrument="solo cello"):
    return melody_score(melody, title="t", instrument=instrument, key=key, bpm=60, beats_per_bar=4)


# --- Pitches ----------------------------------------------------------------------------


def test_degrees_follow_the_key_and_mode():
    assert [degree_pitch("D minor", d) for d in range(1, 8)] == [62, 64, 65, 67, 69, 70, 72]
    assert [degree_pitch("D major", d) for d in range(1, 8)] == [62, 64, 66, 67, 69, 71, 73]
    assert degree_pitch("C major", 1, octave=1) == 72 and degree_pitch("A minor", 1) == 57
    for key in KEYS:
        assert parse_key(key) and 55 <= degree_pitch(key, 1) <= 66


def test_melody_in_another_mode_with_altered_notes_and_articulation():
    minor = melody_notes(CELL, "D minor", "solo cello")
    assert [n.pitch for n in minor] == [62, 65, 69, 74]
    assert [(n.start, n.beats) for n in minor] == [(0, 1), (1, 1), (2, 2), (4, 3)]  # the last rest is silent
    assert [n.pitch for n in melody_notes(CELL, "D major", "solo cello")] == [62, 66, 69, 74]
    altered = melody_notes(notes((1, 0, 1), (6, 0, 1, -1), (4, 0, 2, 1)), "D major", "harp", start=8, articulation="staccato")
    assert [n.pitch for n in altered] == [62, 70, 68]  # lowered sixth, raised fourth
    assert [n.start for n in altered] == [8, 9, 10] and altered[0].beats == pytest.approx(0.4)


@pytest.mark.parametrize(
    "written, bass, tones",
    [
        (chord(5), 9, {9, 0, 4}),  # A minor, the plain triad of D minor
        (chord(5, quality="major"), 9, {9, 1, 4}),  # with the leading tone
        (chord(1, quality="minor_seventh", bass=5), 9, {2, 5, 9, 0}),  # fifth in the bass
        (chord(2, quality="major", alter=-1), 3, {3, 7, 10}),  # Neapolitan: E-flat major
        (chord(1, quality="open_fifth"), 2, {2, 9}),
    ],
)
def test_chords(written, bass, tones):
    low, voiced = chord_pitches(written, "D minor")
    assert low % 12 == bass and {p % 12 for p in voiced} == tones
    assert 36 <= low < 48 <= min(voiced) and max(voiced) < 60


# --- Accompaniment ----------------------------------------------------------------------


@pytest.mark.parametrize("pattern", PATTERNS)
def test_accompaniments_stay_in_the_harmony_and_in_time(pattern):
    lead = melody_notes(CELL, "D minor", "solo cello", start=4)
    backing = Accompaniment(pattern=pattern, instrument="harp")
    events = accompaniment_notes(backing, [chord(1), chord(5)], lead, "D minor", start=4)
    assert events and {n.role for n in events} == {"accompaniment"} and {n.instrument for n in events} == {"harp"}
    assert min(n.start for n in events) == 4 and max(n.start + n.beats for n in events) <= 12
    for n in events:
        assert n.pitch % 12 in ({2, 5, 9} if n.start < 8 else {9, 0, 4})


def test_accompaniments_differ_in_style():
    def play(pattern):
        lead = melody_notes(CELL, "D minor", "solo cello")
        return accompaniment_notes(Accompaniment(pattern=pattern, instrument="harp"), [chord(1), chord(5)], lead, "D minor")

    assert play("none") == []
    assert {n.beats for n in play("sustained")} == {4} and max(n.beats for n in play("staccato")) < 0.5
    assert {n.start for n in play("hymn")} == {0, 1, 2, 4}  # moves with the melody
    assert [(n.start, n.beats) for n in play("drone")] == [(0, 8), (0, 8)]


# --- Sketch of a chapter ----------------------------------------------------------------


def variation(melody_id, instrument, **changes):
    data = {
        "melody": melody_id, "state": "s", "style": "a slow hymn", "kept": "the contour", "techniques": ["reharmonization"],
        "instrument": instrument, "articulation": "legato", "accompaniment": {"pattern": "hymn", "instrument": "muted strings"},
        "chords": [chord(1).model_dump(), chord(6).model_dump()], "notes": [n.model_dump() for n in CELL],
    }  # fmt: skip
    return {**data, **changes}


CHAPTER = ChapterVariations.model_validate(
    {"reading": "r", "beats_per_bar": 4, "chapter": 2, "key": "D major", "tempo_bpm": 60,
     "variations": [variation("london", "harp"), variation("ebenezer_scrooge", "solo cello")]}
)  # fmt: skip


def test_chapter_sketch_plays_each_variation_then_breathes():
    score = chapter_score(CHAPTER, pause_bars=1)
    assert score.beats == 24 and score.duration_s == 24
    lead = [n for n in score.notes if n.role == "melody"]
    assert [n.instrument for n in lead] == ["harp"] * 4 + ["solo cello"] * 4 and lead[4].start == 12
    one = chapter_score(CHAPTER, pause_bars=0, only="ebenezer_scrooge")
    assert one.beats == 8 and {n.instrument for n in one.notes if n.role == "melody"} == {"solo cello"}


# --- What is left of a melody -----------------------------------------------------------


def test_identity_survives_real_transformations():
    same = identity(TUNE, TUNE)
    assert (same.whole, same.head) == (1, 1)
    altered = [n.model_copy(update={"alter": -1}) if n.degree == 6 else n for n in TUNE]
    slower = [n.model_copy(update={"beats": n.beats * 2}) for n in TUNE]
    higher = [n.model_copy(update={"octave": n.octave + 1}) for n in TUNE]
    broken = [x for n in TUNE for x in (n.model_copy(update={"beats": n.beats - 0.5}), *notes((0, 0, 0.5)))]
    for faithful in (altered, slower, higher, broken, TUNE[:5]):
        assert identity(TUNE, faithful) == same
    new_rhythm = [n.model_copy(update={"beats": 1.5}) for n in TUNE]
    assert identity(TUNE, new_rhythm).whole >= 0.7
    ornamented = [x for n in TUNE for x in (n.model_copy(update={"beats": n.beats - 0.5}), *notes((7, -1, 0.5)))]
    assert identity(TUNE, ornamented).whole >= 0.5


def test_identity_drops_for_another_melody():
    other = notes((3, 0, 0.5), (3, 0, 0.5), (3, 0, 0.5), (2, 0, 3), (3, 0, 0.5), (2, 0, 0.5), (3, 0, 3), (2, 0, 0.5))
    assert identity(TUNE, other).whole < 0.4
    upside_down = [n.model_copy(update={"degree": 8 - n.degree}) for n in TUNE]
    assert identity(TUNE, upside_down).whole < 0.5 and identity(TUNE, upside_down, inverted=True).whole == 1


def test_a_repeated_opening_is_found():
    assert identity(TUNE, TUNE[:5] * 3).head == 1


# --- Checks -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, harmony, message",
    [
        (CELL[:-1], [chord(1), chord(5)], "notes last 7 beats but the chords last 8"),
        (CELL[:3], [chord(1)], "1 bars of 4; expected 2 to 4"),
        (CELL, [chord(1), chord(5, beats=3)], "1.75 bars"),
        (CELL, [chord(1, beats=4.5), chord(5, beats=3.5)], "whole number of beats"),
        (notes((1, 0, 0.3), (3, 0, 0.7), (5, 0, 7)), [chord(1), chord(5)], "multiple of 0.5"),
        (notes((1, 0, 4), (2, 0, 4)), [chord(1), chord(5)], "at least 3 notes"),
        (notes((1, -1, 2), (5, 0, 3), (7, 1, 3)), [chord(1), chord(5)], "at most 11"),
    ],
)
def test_melody_problems(line, harmony, message):
    limits = {"min_bars": 2, "max_bars": 4, "beats_per_bar": 4, "shortest": 0.5, "max_span": 11}
    assert melody_problems("m", CELL, [chord(1), chord(5)], **limits) == []
    problems = melody_problems("m", line, harmony, **limits)
    assert any(message in p for p in problems), problems


def test_small_miscounts_are_corrected_at_the_end():
    def fitted(note_beats, chord_beats, bar=4):
        line, harmony = fill_bars(notes(*((1, 0, b) for b in note_beats)), [chord(1, beats=b) for b in chord_beats], bar)
        return [n.beats if n.degree else -n.beats for n in line], [c.beats for c in harmony]  # rests are negative

    assert fitted([4, 4], [4, 4]) == ([4, 4], [4, 4])
    assert fitted([4, 2], [4, 2]) == ([4, 2, -2], [4, 4])  # both stop before the bar line
    assert fitted([4, 3], [4, 4]) == ([4, 3, -1], [4, 4])
    assert fitted([4, 5], [4, 4]) == ([4, 4], [4, 4])  # the last note was too long
    assert fitted([4, 4], [4, 2, 2, 1]) == ([4, 4], [4, 2, 2])
    assert fitted([4, 4, 1], [4, 4]) == ([4, 4, 1], [4, 4])  # would drop a note: left to the checks
    assert fitted([3, 3], [4, 4], bar=3) == ([3, 3], [4, 2])
    assert fitted([4, 4], [4]) == ([4, 4], [4])  # a whole bar is missing: left to the checks


# --- MIDI and preview -------------------------------------------------------------------


def test_midi_file_holds_the_score():
    midi = mido.MidiFile(file=io.BytesIO(score_to_midi(chapter_score(CHAPTER, pause_bars=1))))
    names = [next(m.name for m in t if m.type == "track_name") for t in midi.tracks]
    assert names == ["Chapter 2", "harp", "solo cello", "muted strings (accompaniment)"]
    programs = [next((m.program for m in t if m.type == "program_change"), None) for t in midi.tracks]
    assert programs == [None, 46, 42, 48]
    assert [m.note for m in midi.tracks[2] if m.type == "note_on"] == [62, 66, 69, 74]
    assert midi.length == pytest.approx(24, abs=0.01)


def test_midi_accepts_every_key():
    for key in KEYS:
        assert score_to_midi(score_of(key=key))
    midi = mido.MidiFile(file=io.BytesIO(score_to_midi(score_of(key="F-sharp minor"))))
    assert next(m for m in midi.tracks[0] if m.type == "key_signature").key == "F#m"


def test_gm_programs():
    assert gm_program("Muted strings") == 48 and gm_program("felt piano") == 0
    assert gm_program("harpsichord") == 6 and gm_program("double bass") == 43


def test_preview_plays_the_written_notes():
    sr = 8000
    melody = Melody(character="c", chords=[chord(1)], notes=notes((5, 0, 1), (1, 0, 1), (3, 0, 2)))
    score = score_of(melody, key="A minor")
    audio = render(replace(score, notes=tuple(n for n in score.notes if n.role == "melody")), sr)
    assert len(audio) == 6 * sr and np.abs(audio).max() == pytest.approx(0.7)
    for second, pitch in [(0, 64), (1, 57), (2, 60)]:
        part = audio[round((second + 0.3) * sr) : round((second + 0.9) * sr)]
        peak = np.argmax(np.abs(np.fft.rfft(part))) * sr / len(part)
        assert peak == pytest.approx(440 * 2 ** ((pitch - 69) / 12), abs=2)
    assert np.abs(audio[-sr // 4 :]).max() < 0.01  # silent at the end


# --- Registers ---------------------------------------------------------------------------


def test_a_melody_moves_by_octaves_to_where_its_instrument_can_play():
    # Seen in Metamorphosis, chapter 2: a violin asked to play down to B-flat 2.
    low = [MelodyNote(degree=d, octave=-1, alter=0, beats=1) for d in (3, 5, 1)]
    cello, violin = (melody_notes(low, "G minor", name) for name in ("solo cello", "solo violin"))
    assert [n.pitch for n in cello] == [46, 50, 43]
    assert [n.pitch for n in violin] == [58, 62, 55]  # G3 is its lowest note
    assert [n.pitch for n in melody_notes(low, "G minor", "musical saw")] == [46, 50, 43]  # unknown: as written


def test_chord_notes_move_one_by_one():
    def pitches(instrument):
        found = accompaniment_notes(Accompaniment(pattern="sustained", instrument=instrument), [chord(1)], [], "D minor")
        return sorted(n.pitch for n in found)

    assert pitches("harp") == [38, 50, 53, 57]
    assert pitches("celesta") == [62, 65, 69]  # the bass meets its octave: one note, not two
    assert pitches("solo violin") == [57, 62, 65]


def test_instrument_ranges_use_the_most_precise_name():
    assert instrument_range("bass clarinet")[0] < instrument_range("solo clarinet")[0]
    assert instrument_range("alto flute")[0] < instrument_range("low flute")[0]
    assert instrument_range("warm synth pad") == (0, 127)
