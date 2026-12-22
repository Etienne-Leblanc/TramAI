"""Write a Score as a standard MIDI file, readable by any music software."""

from __future__ import annotations

import io

import mido

from trame.themes import Score

_TICKS_PER_BEAT = 480
_DRUM_CHANNEL = 9

# General MIDI programs (0-based) by keyword found in the instrument name; first match wins.
_PROGRAMS = [
    ("celesta", 8), ("glockenspiel", 9), ("music box", 10), ("vibraphone", 11), ("marimba", 12), ("bell", 14),
    ("harpsichord", 6), ("electric piano", 4), ("piano", 0), ("organ", 19), ("accordion", 21), ("harmonium", 20),
    ("pizzicato", 45), ("harp", 46), ("guitar", 24), ("lute", 24), ("double bass", 43), ("cello", 42),
    ("viola", 41), ("violin", 40), ("string", 48), ("bass clarinet", 71), ("clarinet", 71), ("english horn", 69),
    ("cor anglais", 69), ("oboe", 68), ("bassoon", 70), ("flute", 73), ("horn", 60), ("trumpet", 56),
    ("trombone", 57), ("tuba", 58), ("pad", 89), ("synth", 89), ("drone", 89),
]  # fmt: skip
_DEFAULT_PROGRAM = 0


def gm_program(instrument: str) -> int:
    name = instrument.lower()
    return next((program for word, program in _PROGRAMS if word in name), _DEFAULT_PROGRAM)


def _midi_key(key: str) -> str:
    """'F-sharp minor' -> 'F#m', as mido writes key signatures."""
    tonic, mode = key.rsplit(" ", 1)
    return tonic.replace("-sharp", "#").replace("-flat", "b") + ("m" if mode == "minor" else "")


def score_to_midi(score: Score) -> bytes:
    """One track for the tempo and key, then one per instrument and role."""
    midi = mido.MidiFile(type=1, ticks_per_beat=_TICKS_PER_BEAT)
    end = round(score.beats * _TICKS_PER_BEAT)
    header = mido.MidiTrack(
        [
            mido.MetaMessage("track_name", name=score.title),
            mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(score.bpm)),
            mido.MetaMessage("time_signature", numerator=score.beats_per_bar, denominator=4),
            mido.MetaMessage("key_signature", key=_midi_key(score.key)),
            mido.MetaMessage("end_of_track", time=end),
        ]
    )
    midi.tracks.append(header)

    parts = sorted({(n.role != "melody", n.instrument) for n in score.notes})  # melodies first
    channels = [c for c in range(16) if c != _DRUM_CHANNEL]
    for (is_backing, instrument), channel in zip(parts, channels):
        # (tick, 0 = note off first, message): a repeated note is released before it is played again.
        events = []
        for n in score.notes:
            if (n.role != "melody", n.instrument) == (is_backing, instrument):
                start, stop = round(n.start * _TICKS_PER_BEAT), round((n.start + n.beats) * _TICKS_PER_BEAT)
                events.append((start, 1, mido.Message("note_on", channel=channel, note=n.pitch, velocity=n.velocity)))
                events.append((stop, 0, mido.Message("note_off", channel=channel, note=n.pitch, velocity=0)))
        events.sort(key=lambda e: e[:2])
        track = mido.MidiTrack(
            [
                mido.MetaMessage("track_name", name=instrument + (" (accompaniment)" if is_backing else "")),
                mido.Message("program_change", channel=channel, program=gm_program(instrument)),
            ]
        )
        now = 0
        for tick, _, message in events:
            track.append(message.copy(time=tick - now))
            now = tick
        track.append(mido.MetaMessage("end_of_track", time=max(0, end - now)))
        midi.tracks.append(track)

    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()
