import io
import json

import numpy as np
import pytest
import soundfile as sf

from trame.looping import LoopError, apply_cut, fold_tempo, plan_cut, read_audio
from trame.music.base import GeneratedAudio, MusicGenerator
from trame.pipeline import PipelineError, RunContext, StepStatus, run_step
from trame.steps import s4b_chapter_plans, s5_generate, s6_loop
from tests.fakes import FakeLLM
from tests.test_analysis_steps import analysed, ctx_factory  # noqa: F401 (fixtures)
from tests.test_music_steps import plan_data, with_analyses, with_bible  # noqa: F401 (fixtures)

SR = 22050


def tone(seconds=30.0, sr=SR):
    t = np.arange(round(seconds * sr)) / sr
    left = 0.3 * np.sin(2 * np.pi * 220 * t)
    right = 0.3 * np.sin(2 * np.pi * 330 * t)
    buf = io.BytesIO()
    sf.write(buf, np.stack([left, right], axis=1), sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


class FakeGenerator(MusicGenerator):
    def __init__(self, audio, model="stable-audio-3-medium", negative_prompt=True):
        self.audio = audio
        self.model = model
        self.supports_negative_prompt = negative_prompt
        self.requests = []

    def generate(self, request, *, step):
        self.requests.append((step, request))
        return GeneratedAudio(audio=self.audio, format="wav", model=self.model, seed=42, generation_time_s=1.0,
                              cost_usd=0.0376)


# --- Loop cutting ---------------------------------------------------------------

CUT = dict(bpm=60, beats_per_bar=4, trim_start_s=4.0, trim_end_s=8.0, crossfade_s=1.5, snap_window_s=0.5)


def test_cut_holds_whole_bars():
    cut = plan_cut(30 * SR, SR, **CUT)
    # 30 - 4 - 8 - 1.5 = 16.5 s available, bars of 4 s
    assert (cut.bars, cut.duration_s, cut.start_s, cut.snapped_to_beat) == (4, 16.0, 4.0, False)


def test_cut_snaps_to_a_near_beat_only():
    assert plan_cut(30 * SR, SR, **CUT, beat_times=np.array([1.0, 4.3, 9.0])).start_s == 4.3
    assert plan_cut(30 * SR, SR, **CUT, beat_times=np.array([1.0, 5.0])).start_s == 4.0


def test_cut_too_short():
    with pytest.raises(LoopError, match="too short"):
        plan_cut(15 * SR, SR, **CUT)


def test_seam_is_continuous():
    data, sr, subtype = read_audio(tone())
    cut = plan_cut(len(data), sr, **CUT)
    loop = apply_cut(data, sr, cut, CUT["crossfade_s"])
    assert loop.shape == (round(16.0 * sr), 2) and subtype == "PCM_16"
    largest_step = np.abs(np.diff(loop, axis=0)).max()
    assert np.abs(loop[0] - loop[-1]).max() <= largest_step * 1.1


def test_fold_tempo():
    assert fold_tempo(172, 80) == 86
    assert fold_tempo(110, 68) == 55
    assert fold_tempo(35, 72) == 70


# --- Steps -------------------------------------------------------------------------


@pytest.fixture
def planned(with_bible, monkeypatch):
    monkeypatch.setattr(s4b_chapter_plans, "make_llm_client",
                        lambda cfg, costs: FakeLLM(lambda s, u, t: t.model_validate(plan_data())))
    run_step(s4b_chapter_plans.STEP, with_bible)
    return with_bible


def test_generate_once_per_chapter(planned, ctx_factory, monkeypatch):  # noqa: F811
    generator = FakeGenerator(tone())
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: generator)

    assert run_step(s5_generate.STEP, ctx_factory(chapters=[2])) is StepStatus.RAN
    step, request = generator.requests[0]
    plan = s4b_chapter_plans.load_chapter_plan(planned, 2)
    assert step == "generate"
    assert (request.prompt, request.negative_prompt, request.seed, request.duration_s) == (
        plan.prompt, plan.negative_prompt, 42, 170)
    audio, track = s5_generate.load_track(planned, 2)
    assert audio == generator.audio and track.requested_bpm == 66 and track.seed == 42

    run_step(s5_generate.STEP, planned)
    assert len(generator.requests) == 3  # chapters 1 and 3 only
    assert run_step(s5_generate.STEP, planned) is StepStatus.SKIPPED


ELEVEN = "elevenlabs-music-2-5"


def with_model(ctx, model):
    return RunContext(book_id=ctx.book_id, config=ctx.config.with_music_model(model))


def test_generate_follows_the_chosen_model(planned, monkeypatch):
    generator = FakeGenerator(tone(), model=ELEVEN, negative_prompt=False)
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: generator)
    ctx = with_model(planned, ELEVEN)

    run_step(s5_generate.STEP, ctx)
    _, request = generator.requests[0]
    assert (request.duration_s, request.negative_prompt) == (120, "")  # the model's own duration
    assert s5_generate.existing_model(ctx) == ELEVEN


def test_generate_never_mixes_models(planned, ctx_factory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: FakeGenerator(tone()))
    assert s5_generate.existing_model(planned) is None
    run_step(s5_generate.STEP, ctx_factory(chapters=[2]))
    assert s5_generate.existing_model(planned) == "stable-audio-3-medium"

    generator = FakeGenerator(tone(), model=ELEVEN)
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: generator)
    with pytest.raises(PipelineError, match="generated with 'stable-audio-3-medium'"):
        run_step(s5_generate.STEP, with_model(planned, ELEVEN))
    assert generator.requests == []  # nothing paid


def test_generate_needs_every_plan_before_paying(with_bible, monkeypatch):
    generator = FakeGenerator(tone())
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: generator)
    with pytest.raises(PipelineError, match="No plan for chapter 1"):
        run_step(s5_generate.STEP, with_bible)
    assert generator.requests == []


def test_loop_step(planned, monkeypatch):
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: FakeGenerator(tone()))
    run_step(s5_generate.STEP, planned)

    assert run_step(s6_loop.STEP, planned) is StepStatus.RAN
    wav, meta = s6_loop.paths(planned, 1)
    info = json.loads(meta.read_text(encoding="utf-8"))
    bar = 4 * 60 / 66
    assert info["bars"] == int((30 - info["start_s"] - 8 - 1.5) // bar)
    assert info["duration_s"] == pytest.approx(info["bars"] * bar, abs=1e-3)
    data, sr = sf.read(wav, always_2d=True)
    assert (sr, data.shape[1], sf.info(wav).subtype) == (SR, 2, "PCM_16")
    assert len(data) == round(info["bars"] * bar * sr)
    assert run_step(s6_loop.STEP, planned) is StepStatus.SKIPPED


def test_loop_end_margin_follows_the_model_of_the_track(planned, monkeypatch):
    monkeypatch.setattr(s5_generate, "make_music_generator",
                        lambda cfg, costs: FakeGenerator(tone(40.0), model=ELEVEN, negative_prompt=False))
    ctx = with_model(planned, ELEVEN)
    run_step(s5_generate.STEP, ctx)
    run_step(s6_loop.STEP, planned)  # the default model is configured: the track's own model wins
    info = json.loads(s6_loop.paths(planned, 1)[1].read_text(encoding="utf-8"))
    assert info["trim_end_s"] == 18.0
    bar = 4 * 60 / 66
    assert info["bars"] == int((40 - info["start_s"] - 18 - 1.5) // bar)
    assert planned.config.loop_trim_end_s("stable-audio-3-medium") == 8.0
    assert planned.config.loop_trim_end_s("unknown") == 8.0


def test_loop_needs_audio(planned):
    with pytest.raises(PipelineError, match="No audio for chapter 1"):
        run_step(s6_loop.STEP, planned)
