"""Steps 4c (composition) and 4d (variations), their previews and the `trame themes` command."""

import copy
import json
import os
from dataclasses import replace

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from trame import theme_previews
from trame.cli import app
from trame.llm.base import LLMError
from trame.pipeline import PipelineError, StepStatus, run_step
from trame.schemas import chapter_variations_output_for, themes_output_for
from trame.steps import STEPS, s4c_themes, s4d_theme_variations, s4e_theme_solos
from trame.themes import Identity
from tests.fakes import FakeLLM
from tests.test_analysis_steps import analysed, ctx_factory  # noqa: F401 (fixtures)
from tests.test_cli import write_config
from tests.test_music_steps import BIBLE, plan_data, with_analyses, with_bible  # noqa: F401 (fixtures)
from tests.test_themes import MELODY, chord, notes, variation

MELODY_DATA = MELODY.model_dump()


def tune(chords, *items):
    return {"character": "c", "chords": [c.model_dump() for c in chords], "notes": [n.model_dump() for n in notes(*items)]}


# Falls and turns, unlike the rising arch of MELODY.
CITY = tune([chord(1), chord(5)], (6, 0, 1.5), (5, 0, 0.5), (6, 0, 1.5), (2, 0, 0.5), (3, 0, 0.5), (2, 0, 3.5))
_PHRASE = [(5, -1, 3), (2, 0, 1), (1, 0, 3), (4, 0, 1), (3, 0, 3), (2, 0, 1)]
MAIN = tune([chord(1), chord(4)] * 4, *_PHRASE, (5, -1, 4), *_PHRASE, (2, 0, 4))
MELODIES = {"main_theme": MAIN, "ebenezer_scrooge": MELODY_DATA, "london": CITY}


def use(melody):
    return {"melody": melody, "reason": f"{melody} is here", "direction": f"show {melody} broken"}


THEMES = {
    "selection": "The miser and his city.",
    "main_theme": {"meaning": "the thaw", "instrument": "muted strings", "evolution": "frozen, then flowing",
                   "melody": MAIN},
    "motifs": [
        {"id": "ebenezer_scrooge", "name": "Scrooge", "kind": "character", "meaning": "the miser",
         "instrument": "solo cello", "evolution": "dry, then singing", "melody": MELODY_DATA},
        {"id": "london", "name": "The cold city", "kind": "place", "meaning": "the fog", "instrument": "harp",
         "evolution": "from fog to bells", "melody": CITY},
    ],
    "chapters": [
        {"chapter": 1, "uses": [use("london"), use("ebenezer_scrooge")]},
        {"chapter": 2, "uses": [use("main_theme")]},
        {"chapter": 3, "uses": [use("ebenezer_scrooge")]},
    ],
}  # fmt: skip
INSTRUMENTS = {"main_theme": "muted strings", "ebenezer_scrooge": "solo cello", "london": "harp"}


def changed(edit, data=THEMES):
    data = copy.deepcopy(data)
    edit(data)
    return data


def chapter_answer(*melodies, **changes):
    variations = []
    for m in melodies:
        harmony = [chord(6).model_dump()] * len(MELODIES[m]["chords"])
        variations.append(variation(m, INSTRUMENTS[m], notes=MELODIES[m]["notes"], chords=harmony) | changes)
    return {"reading": "r", "beats_per_bar": 4, "variations": variations}


def answers(*replies):
    replies = iter(replies)
    return FakeLLM(lambda step, user, output_type: output_type.model_validate(next(replies)))


def whole_book():
    """Answers for the themes, then for chapters 1 to 3."""
    return answers(THEMES, *(chapter_answer(*(u["melody"] for u in c["uses"])) for c in THEMES["chapters"]))


@pytest.fixture
def with_themes(with_bible):  # noqa: F811
    s4c_themes.compose(with_bible, answers(THEMES))
    return with_bible


def test_a_book_without_themes_skips_their_steps(with_bible, monkeypatch):  # noqa: F811
    for step in (s4c_themes.STEP, s4d_theme_variations.STEP, s4e_theme_solos.STEP):
        assert step in STEPS and run_step(step, with_bible) is StepStatus.SKIPPED
    assert not s4c_themes.output_path(with_bible).exists()


# --- 4c ---------------------------------------------------------------------------------


def test_schema_restricts_instruments_and_ids():
    out_type = themes_output_for(BIBLE["palette"])
    out_type.model_validate(THEMES)
    for edit in (
        lambda d: d["main_theme"].update(instrument="tuba"),
        lambda d: d["motifs"][1].update(instrument="tuba"),
        lambda d: d["motifs"][1].update(id="ebenezer_scrooge"),
        lambda d: d["motifs"][1].update(id="main_theme"),
        lambda d: d["motifs"][1].update(kind="weather"),
        lambda d: d["chapters"][0].update(uses=[]),
    ):
        with pytest.raises(ValidationError):
            out_type.model_validate(changed(edit))


def test_the_composer_reads_every_chapter(with_bible, monkeypatch):  # noqa: F811
    llm = answers(THEMES)
    monkeypatch.setattr(s4c_themes, "make_llm_client", lambda cfg, costs: llm)
    ctx = replace(with_bible, config=with_bible.config.with_themes(True))
    assert run_step(s4c_themes.STEP, ctx) is StepStatus.RAN
    assert run_step(s4c_themes.STEP, ctx) is StepStatus.SKIPPED
    [(step, system, user)] = llm.calls
    assert step == "themes" and "a place that matters" in system and "$" not in system + user
    assert "## Chapter 2: CHAPTER 2\nSummary: Summary 2.\nPlaces: London" in user
    assert "Characters present (importance): ebenezer_scrooge (1)" in user


@pytest.mark.parametrize(
    "edit, message",
    [
        (lambda d: d["motifs"][0].update(id="nobody"), "takes its id from the book analysis"),
        (lambda d: d["motifs"][0].update(instrument="celesta"), "gives this character the solo cello"),
        (lambda d: d["chapters"].pop(), "exactly one entry per chapter"),
        (lambda d: d["chapters"][1]["uses"][0].update(melody="the_sea"), "unknown melody 'the_sea'"),
        (lambda d: d["chapters"][0]["uses"].pop(0), "never heard in any chapter: london"),
        (lambda d: d["chapters"][0]["uses"][0].update(melody="ebenezer_scrooge"), "listed twice"),
        (lambda d: d["main_theme"].update(melody=MELODY_DATA), "2 bars of 4; expected 8"),
        (lambda d: d["motifs"][1].update(melody=MELODY_DATA), "ebenezer_scrooge and london sound alike (100%"),
    ],
)
def test_a_broken_rule_is_sent_back_once(with_bible, edit, message):  # noqa: F811
    llm = answers(changed(edit), THEMES)
    s4c_themes.compose(with_bible, llm)
    assert len(llm.calls) == 2 and message in llm.calls[1][2]


def test_weak_themes_are_named():
    def weak(kinds, chapters):
        """`kinds`: of motifs m1, m2...; `chapters`: the numbers of the motifs heard in each chapter."""
        out = copy.deepcopy(THEMES)
        out["motifs"] = [{**out["motifs"][1], "id": f"m{i}", "kind": kind} for i, kind in enumerate(kinds, 1)]
        out["chapters"] = [{"chapter": n, "uses": [use(f"m{i}") for i in used]} for n, used in enumerate(chapters, 1)]
        return " / ".join(s4c_themes.weaknesses(themes_output_for(BIBLE["palette"]).model_validate(out)))

    twice = [(1, 2, 3)] * 2
    assert "every motif is a character" in weak(["character"] * 3, twice)
    assert "every motif is a character" not in weak(["character", "character", "group"], twice)
    assert "one chapter only" not in weak(["place", "idea", "group"], [(1, 2, 3), (1,)])
    assert "3 motifs are heard in one chapter only (m1, m2, m3)" in weak(["place", "idea", "group"], [(1, 2), (3,)])
    assert "m1 and m2 sound alike (100%" in weak(["place", "idea"], [(1, 2)] * 2)
    copied = changed(lambda d: d["motifs"][1]["melody"].update(notes=MAIN["notes"][:7]))
    out = themes_output_for(BIBLE["palette"]).model_validate(copied)
    assert any("london opens like the main theme" in w for w in s4c_themes.weaknesses(out))


def test_weak_themes_are_kept_after_one_retry(with_bible):  # noqa: F811
    weak = changed(lambda d: d["motifs"][1].update(melody=MELODY_DATA))
    llm = answers(weak, weak)
    assert s4c_themes.compose(with_bible, llm).motifs[1].id == "london" and len(llm.calls) == 2


def test_a_character_motif_needs_the_character_in_the_chapter(with_bible):  # noqa: F811
    path = with_bible.run_dir / "chapter_analysis" / "chapter_analysis_03.json"
    analysis = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**analysis, "characters_present": []}), encoding="utf-8")
    with pytest.raises(LLMError, match="chapter 3: ebenezer_scrooge is not present"):
        s4c_themes.compose(with_bible, answers(THEMES, THEMES))
    assert not s4c_themes.output_path(with_bible).exists()


def test_themes_need_the_earlier_steps(ctx_factory):  # noqa: F811
    with pytest.raises(PipelineError, match="missing: 1, 2, 3"):
        s4c_themes.compose(ctx_factory(), answers())


# --- 4d ---------------------------------------------------------------------------------


def test_each_chapter_is_rewritten_knowing_the_earlier_variations(with_themes):
    llm = answers(chapter_answer("london", "ebenezer_scrooge"), chapter_answer("main_theme"), chapter_answer("ebenezer_scrooge"))
    s4d_theme_variations.run(with_themes, llm)
    assert [c[0] for c in llm.calls] == ["theme_variations"] * 3
    _, system, first = llm.calls[0]
    assert "harmonic_corruption" in system and "$" not in system + first
    assert "Stands for: The cold city (place): the fog" in first and "Direction for this chapter: show london broken" in first
    assert "(first hearing in the book)" in first
    assert "- Chapter 1: a slow hymn (reharmonization; solo cello). s" in llm.calls[2][2]

    saved = s4d_theme_variations.load_variations(with_themes, 3)
    assert (saved.chapter, saved.key, saved.tempo_bpm) == (3, "D minor", 70)
    s4d_theme_variations.run(with_themes, answers())  # nothing left to pay


def test_a_variation_uses_the_key_and_tempo_of_the_chapter_plan(with_themes):
    plan = {**plan_data(key="D major", tempo_bpm=64), "chapter": 1, "prompt": "p", "negative_prompt": "n"}
    path = with_themes.run_dir / "chapter_plans" / "chapter_plan_01.json"
    path.parent.mkdir()
    path.write_text(json.dumps(plan), encoding="utf-8")
    llm = answers(chapter_answer("london", "ebenezer_scrooge"), chapter_answer("main_theme"), chapter_answer("ebenezer_scrooge"))
    s4d_theme_variations.run(with_themes, llm)
    assert "Key: D major. Tempo: 64 BPM." in llm.calls[0][2] and "A solo cello plays short, dry phrases" in llm.calls[0][2]
    assert "(no plan yet)" in llm.calls[1][2]
    assert s4d_theme_variations.load_variations(with_themes, 1).key == "D major"


ALIEN = [{"degree": d, "octave": 0, "alter": 0, "beats": b} for d, b in [(7, 0.5), (6, 2.5), (7, 0.5), (6, 2.5), (7, 0.5), (6, 1.5)]]


@pytest.mark.parametrize(
    "bad, message",
    [
        (chapter_answer("ebenezer_scrooge", "london"), "in this order: london, ebenezer_scrooge"),
        (chapter_answer("london", "ebenezer_scrooge", notes=ALIEN), "no longer recognisable"),
        (chapter_answer("london", "ebenezer_scrooge", chords=MELODY_DATA["chords"]), "are those of the original"),
        (chapter_answer("london", "ebenezer_scrooge", chords=[chord(1).model_dump()]), "but the chords last 4"),
    ],
)
def test_a_bad_variation_is_sent_back_once(with_themes, bad, message):
    good = chapter_answer("london", "ebenezer_scrooge")
    llm = answers(bad, good, chapter_answer("main_theme"), chapter_answer("ebenezer_scrooge"))
    s4d_theme_variations.run(with_themes, llm)
    assert len(llm.calls) == 4 and message in llm.calls[1][2]


@pytest.mark.parametrize(
    "whole, head, techniques, accepted",
    [
        (0.6, 0.6, ["reharmonization"], True),
        (0.3, 1.0, ["fragmentation"], True),  # only the opening, quoted exactly
        (0.3, 0.7, ["fragmentation"], False),
        (0.3, 1.0, ["reharmonization"], False),  # does not say that it only quotes
    ],
)
def test_what_counts_as_recognisable(with_themes, monkeypatch, whole, head, techniques, accepted):
    monkeypatch.setattr(s4d_theme_variations, "identity", lambda *a, **kw: Identity(whole, head))
    themes = s4c_themes.load_themes(with_themes)
    out = chapter_variations_output_for(BIBLE["palette"], ["ebenezer_scrooge"]).model_validate(
        chapter_answer("ebenezer_scrooge", techniques=techniques)
    )
    assert (s4d_theme_variations.weaknesses(out, themes) == []) is accepted


def test_a_miscounted_bar_is_corrected_without_another_call(with_themes):
    short = [chord(6, beats=4).model_dump(), chord(6, beats=2).model_dump()]
    llm = answers(chapter_answer("london", "ebenezer_scrooge", chords=short), chapter_answer("main_theme"), chapter_answer("ebenezer_scrooge"))
    s4d_theme_variations.run(with_themes, llm)
    assert len(llm.calls) == 3
    assert [c.beats for c in s4d_theme_variations.load_variations(with_themes, 1).variations[0].chords] == [4, 4]


def test_a_first_hearing_may_be_the_melody_as_composed(with_themes):
    plain = {"chords": MELODY_DATA["chords"], "techniques": ["plain_statement"]}
    llm = answers(chapter_answer("london", "ebenezer_scrooge", **plain), chapter_answer("main_theme"), chapter_answer("ebenezer_scrooge"))
    s4d_theme_variations.run(with_themes, llm)
    assert len(llm.calls) == 3


def test_variation_schema_is_restricted_to_the_chapter():
    out_type = chapter_variations_output_for(BIBLE["palette"], ["london"])
    out_type.model_validate(chapter_answer("london"))
    for bad in (chapter_answer("main_theme"), chapter_answer("london", instrument="tuba"),
                chapter_answer("london", techniques=["magic"]),
                chapter_answer("london", accompaniment={"pattern": "hymn", "instrument": "tuba"})):  # fmt: skip
        with pytest.raises(ValidationError):
            out_type.model_validate(bad)


def test_composing_again_makes_the_variations_out_of_date(with_themes):
    s4d_theme_variations.run(with_themes, answers(*(chapter_answer(*(u["melody"] for u in c["uses"])) for c in THEMES["chapters"])))
    assert not s4d_theme_variations.is_missing(with_themes, 1)
    themes = s4c_themes.output_path(with_themes)
    later = s4d_theme_variations.variation_path(with_themes, 3).stat().st_mtime + 5
    os.utime(themes, (later, later))
    assert s4d_theme_variations.missing_calls(with_themes).chapters == 3


# --- Previews and command ---------------------------------------------------------------


def test_command_asks_before_paying_then_reuses_everything(with_bible, tmp_path, monkeypatch):  # noqa: F811
    llm = whole_book()
    for step in (s4c_themes, s4d_theme_variations):
        monkeypatch.setattr(step, "make_llm_client", lambda cfg, costs: llm)
    monkeypatch.setattr(theme_previews, "SAMPLE_RATE", 8000)  # faster previews
    args = ["themes", "--book", "book", "--config", write_config(tmp_path)]
    refused = CliRunner().invoke(app, args, input="n\n")
    assert refused.exit_code == 1 and "4 paid call(s) (themes: 1, chapters: 3)" in refused.output and not llm.calls

    stale = with_bible.run_dir / "themes" / "melody_old.wav"
    stale.parent.mkdir()
    stale.write_bytes(b"old")
    accepted = CliRunner().invoke(app, args, input="y\n")
    assert accepted.exit_code == 0, accepted.output
    assert "Weak point" not in accepted.output
    assert "- The cold city [place, harp]: the fog" in accepted.output
    assert "  - london: a slow hymn [reharmonization] (likeness 100%, opening 100%)" in accepted.output

    names = {p.name for p in stale.parent.iterdir()}
    melodies = ["main_theme", "ebenezer_scrooge", "london"]
    both = [f"melody_{m}" for m in melodies] + [f"chapter_{n:02d}" for n in (1, 2, 3)]
    assert names == {f"{n}.{ext}" for n in both for ext in ("wav", "mid")} | {f"evolution_{m}.wav" for m in melodies}

    again = CliRunner().invoke(app, args)
    assert again.exit_code == 0 and "paid call" not in again.output and len(llm.calls) == 4
