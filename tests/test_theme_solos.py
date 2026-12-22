"""Step 4e, then guided generation and loop, on a book with melodic themes. No paid API."""

import json
from dataclasses import replace

import pytest
import soundfile as sf

from trame.music.base import GeneratedAudio, MusicGenerator
from trame.pipeline import PipelineError, StepStatus, run_step
from trame.player.app import book_themes, chapter_themes
from trame.schemas import SoloTrack
from trame.steps import s4b_chapter_plans, s4d_theme_variations, s4e_theme_solos, s5_generate, s6_loop
from trame.tracks import uses_themes
from tests.test_analysis_steps import analysed, ctx_factory  # noqa: F401 (fixtures)
from tests.test_audio_steps import FakeGenerator, planned, tone  # noqa: F401 (fixtures)
from tests.test_music_steps import with_analyses, with_bible  # noqa: F401 (fixtures)
from tests.test_theme_steps import THEMES, answers, chapter_answer, with_themes  # noqa: F401 (fixtures)


class Echo(MusicGenerator):
    """Plays the guide back, except for the instruments of `deaf` while they last."""

    def __init__(self, deaf=()):
        self.deaf = list(deaf)
        self.requests = []

    def generate(self, request, *, step):
        self.requests.append((step, request))
        lost = next((d for d in self.deaf if d in request.prompt), None)
        if lost:
            self.deaf.remove(lost)
        audio = tone(request.duration_s) if lost else request.guide
        return GeneratedAudio(audio=audio, format="wav", model="stable-audio-3-medium", seed=request.seed,
                              generation_time_s=1.0, cost_usd=0.0417)  # fmt: skip


@pytest.fixture
def ctx(with_themes, planned):  # noqa: F811
    """Themes on, variations written, short tracks."""
    llm = answers(*(chapter_answer(*(u["melody"] for u in c["uses"])) for c in THEMES["chapters"]))
    s4d_theme_variations.run(with_themes, llm)
    config = with_themes.config.with_themes(True)
    short = {"solo_track_s": 10.0, "min_loop_s": 10.0}
    return replace(with_themes, config=config.model_copy(update={"themes": config.themes.model_copy(update=short)}))


def test_one_paid_track_per_instrument_then_a_guide_per_chapter(ctx):
    generator = Echo()
    s4e_theme_solos.run(ctx, generator)
    prompts = sorted(r.prompt.split(",")[1] for _, r in generator.requests)
    assert prompts == [
        " a small section of muted strings playing a slow", " a solo cello playing a slow", " a solo harp playing a slow",
    ]  # fmt: skip
    assert {(step, r.guide_noise, r.seed) for step, r in generator.requests} == {("theme_solos", 0.64, 42)}

    wav, guide = s4e_theme_solos.load_guide(ctx, 1)
    assert [(g.melody, g.part, g.instrument, g.heard) for g in guide.lines] == [
        ("london", "lead", "harp", 1), ("london", "backing", "muted strings", None),
        ("ebenezer_scrooge", "lead", "solo cello", 1), ("ebenezer_scrooge", "backing", "muted strings", None),
    ]  # fmt: skip
    assert guide.start_s == 4 and guide.duration_s == pytest.approx(4 + guide.loop_s + 9.5, abs=0.01)
    assert guide.loop_s == pytest.approx(guide.bars * 4 * 60 / 66) and s4e_theme_solos.excerpt_path(ctx, 1, "london").is_file()

    # Nothing is paid twice: neither a new run, nor guides to write again.
    s4e_theme_solos.run(ctx, Echo())
    for path in s4e_theme_solos.outputs(ctx):
        path.unlink()
    s4e_theme_solos.run(ctx, None)
    assert run_step(s4e_theme_solos.STEP, ctx) is StepStatus.SKIPPED


def test_a_lost_melody_gets_one_more_try_and_the_best_take_wins(ctx):
    generator = Echo(deaf=["cello"])
    s4e_theme_solos.run(ctx, generator)
    again = [r for _, r in generator.requests if "cello" in r.prompt]
    assert len(generator.requests) == 4 and [r.seed for r in again] == [42, 43]
    cello = [g for g in s4e_theme_solos.load_guide(ctx, 3)[1].lines if g.instrument == "solo cello"]
    assert cello[0].solo == "solo_cello_2.wav" and cello[0].heard == 1


def test_a_melody_lost_twice_is_kept_without_a_third_payment(ctx):
    generator = Echo(deaf=["cello", "cello"])
    s4e_theme_solos.run(ctx, generator)
    assert len(generator.requests) == 4
    s4e_theme_solos.paths(ctx, 1)[0].unlink()
    s4e_theme_solos.run(ctx, None)


def test_solos_paid_before_a_failure_are_kept(ctx):
    class Broken(Echo):
        def generate(self, request, *, step):
            if "harp" in request.prompt:
                raise RuntimeError("network")
            return super().generate(request, step=step)

    with pytest.raises(RuntimeError, match="network"):
        s4e_theme_solos.run(ctx, Broken())
    generator = Echo()
    s4e_theme_solos.run(ctx, generator)
    assert ["harp" in r.prompt for _, r in generator.requests] == [True]
    saved = sorted(p.stem for p in (ctx.run_dir / "theme_solos").glob("*.json"))
    assert saved == ["harp_1", "muted_strings_1", "solo_cello_1"]
    SoloTrack.model_validate_json((ctx.run_dir / "theme_solos" / "harp_1.json").read_text(encoding="utf-8"))


def test_new_notes_make_the_guide_again(ctx):
    s4e_theme_solos.run(ctx, Echo())
    s4d_theme_variations.variation_path(ctx, 2).unlink()
    s4d_theme_variations.run(ctx, answers(chapter_answer("main_theme")))
    assert [p.exists() for p in s4e_theme_solos.paths(ctx, 2)] == [False, False] and s4e_theme_solos.paths(ctx, 1)[0].exists()


def test_the_track_follows_the_guide_and_the_loop_its_cycle(ctx, monkeypatch):
    s4e_theme_solos.run(ctx, Echo())
    generator = Echo()
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: generator)
    run_step(s5_generate.STEP, ctx)
    guide_wav, guide = s4e_theme_solos.load_guide(ctx, 1)
    _, request = generator.requests[0]
    assert (request.guide, request.guide_noise, request.duration_s) == (guide_wav, 0.5, guide.duration_s)
    assert request.prompt == s4b_chapter_plans.load_chapter_plan(ctx, 1).prompt
    assert s5_generate.load_track(ctx, 1)[1].guide == guide

    run_step(s6_loop.STEP, ctx)
    wav, meta = s6_loop.paths(ctx, 1)
    info = json.loads(meta.read_text(encoding="utf-8"))
    assert (info["start_s"], info["bars"], info["snapped_to_beat"]) == (4, guide.bars, False)
    assert sf.info(wav).duration == pytest.approx(guide.loop_s, abs=0.001)
    assert info["melody_heard"] >= 0.8 and info["melody_chance"] < 0.6

    # The player tells what the melodies stand for, and plays each one alone.
    chapter, book = chapter_themes(ctx, 1), book_themes(ctx)
    assert chapter.count("<audio") == 2 and "theme_guides/chapter_01_london.wav" in chapter
    assert book.count("<audio") == sum(len(c["uses"]) for c in THEMES["chapters"]) and "Main theme" in book


def test_guides_are_needed_before_paying(ctx, monkeypatch):
    generator = Echo()
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: generator)
    with pytest.raises(PipelineError, match="No audio guide for chapter 1"):
        run_step(s5_generate.STEP, ctx)
    assert generator.requests == []


def test_a_book_keeps_the_way_its_first_tracks_were_made(ctx, monkeypatch):
    assert uses_themes(ctx) and not uses_themes(replace(ctx, config=ctx.config.with_music_model("elevenlabs-music-2-5")))
    off = replace(ctx, config=ctx.config.with_themes(False))
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: FakeGenerator(tone()))
    run_step(s5_generate.STEP, replace(off, chapters=[1]))
    assert not uses_themes(ctx)  # made without themes: running it again pays for none
    assert chapter_themes(ctx, 1) == book_themes(ctx) == ""  # its tracks do not play them
    assert run_step(s4e_theme_solos.STEP, ctx) is StepStatus.SKIPPED
    assert uses_themes(replace(ctx, force=True)) and not uses_themes(replace(ctx, force=True, chapters=[1]))
