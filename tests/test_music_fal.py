import io
import wave

import pytest

from trame.costs import CostLog
from trame.music.base import MusicRequest
from trame.music.fal import ElevenLabsMusicGenerator, FalMusicGenerator, pcm_to_wav


class FakeFalClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def subscribe(self, application, arguments, **kwargs):
        self.calls.append((application, arguments))
        return self.response

    def upload(self, data, content_type):
        return f"https://example.test/{content_type}/{len(data)}"


OK_RESPONSE = {"audio": {"url": "https://example.test/a.wav"}, "seed": 1234, "prompt": "p"}


def make(config, tmp_path, response=OK_RESPONSE):
    client = FakeFalClient(response)
    costs = CostLog(tmp_path / "run")
    gen = FalMusicGenerator(config.music, client, costs, fetch=lambda url: b"RIFF-fake-" + url.encode())
    return gen, client, costs


def test_generate_sends_config_parameters(config, tmp_path):
    gen, client, _ = make(config, tmp_path)
    req = MusicRequest(prompt="calm piano", negative_prompt="vocals", duration_s=170, seed=42)

    out = gen.generate(req, step="reference")

    application, args = client.calls[0]
    assert application == "fal-ai/stable-audio-3/medium/text-to-audio"
    assert args == {
        "prompt": "calm piano",
        "negative_prompt": "vocals",
        "duration": 170,
        "num_inference_steps": 8,
        "enable_prompt_expansion": False,
        "output_format": "wav",
        "seed": 42,
    }
    assert out.audio == b"RIFF-fake-https://example.test/a.wav"
    assert out.seed == 1234
    assert out.format == "wav"
    assert out.cost_usd == pytest.approx(0.0376)


def test_seed_is_omitted_when_not_given(config, tmp_path):
    gen, client, _ = make(config, tmp_path)
    gen.generate(MusicRequest(prompt="x", duration_s=10), step="reference")
    assert "seed" not in client.calls[0][1]


def test_each_call_is_logged(config, tmp_path):
    gen, _, costs = make(config, tmp_path)
    gen.generate(MusicRequest(prompt="x", duration_s=170), step="reference")
    gen.generate(MusicRequest(prompt="y", duration_s=170), step="reference")
    entries = costs.entries()
    assert [(e.step, e.kind, e.generations, e.audio_seconds) for e in entries] == [
        ("reference", "music", 1, 170),
        ("reference", "music", 1, 170),
    ]
    assert costs.total() == pytest.approx(2 * 0.0376)


def test_bad_response_is_still_logged(config, tmp_path):
    gen, _, costs = make(config, tmp_path, response={"nope": True})
    with pytest.raises(RuntimeError, match="Unexpected fal.ai response"):
        gen.generate(MusicRequest(prompt="x", duration_s=10), step="reference")
    assert len(costs.entries()) == 1


def test_inpaint_not_implemented(config, tmp_path):
    gen, _, _ = make(config, tmp_path)
    with pytest.raises(NotImplementedError):
        gen.inpaint()


ELEVEN = "elevenlabs-music-2-5"


def test_a_guide_goes_to_the_audio_to_audio_endpoint(config, tmp_path):
    gen, client, costs = make(config, tmp_path)
    out = gen.generate(MusicRequest(prompt="p", duration_s=170, seed=42, guide=b"12345", guide_noise=0.6), step="t")
    [(application, args)] = client.calls
    assert application == "fal-ai/stable-audio-3/medium/audio-to-audio"
    assert args["audio_url"] == "https://example.test/audio/wav/5" and args["init_noise_level"] == 0.6
    assert (args["duration"], args["seed"], args["output_format"]) == (170, 42, "wav")
    assert out.cost_usd == costs.total() == 0.0417


def test_a_model_without_guide_refuses_before_paying(config, tmp_path):
    gen, client, costs = make_eleven(config, tmp_path, b"")
    with pytest.raises(ValueError, match="cannot follow an audio guide"):
        gen.generate(MusicRequest(prompt="p", duration_s=120, guide=b"1", guide_noise=0.5), step="t")
    assert not client.calls and costs.total() == 0


def make_eleven(config, tmp_path, audio: bytes):
    client = FakeFalClient({"audio": {"url": "https://example.test/a.pcm"}})
    costs = CostLog(tmp_path / "run")
    gen = ElevenLabsMusicGenerator(config.with_music_model(ELEVEN).music, client, costs, fetch=lambda url: audio)
    return gen, client, costs


def wav_info(data: bytes) -> tuple[int, int, float]:
    with wave.open(io.BytesIO(data)) as w:
        return w.getnchannels(), w.getframerate(), w.getnframes() / w.getframerate()


def test_elevenlabs_arguments_cost_and_wav(config, tmp_path):
    stereo_pcm = bytes(48000 * 2 * 2 * 120)  # 120 s of 16-bit stereo silence
    gen, client, costs = make_eleven(config, tmp_path, stereo_pcm)
    req = MusicRequest(prompt="calm piano", negative_prompt="vocals", duration_s=120, seed=42)

    out = gen.generate(req, step="generate")

    application, args = client.calls[0]
    assert application == "elevenlabs/music/v2.5"
    assert args == {
        "prompt": "calm piano",
        "force_instrumental": True,
        "music_length_ms": 120000,
        "output_format": "pcm_48000",
    }  # no negative prompt and no seed: this model takes neither with a plain prompt
    assert not gen.supports_negative_prompt
    assert out.format == "wav"
    assert wav_info(out.audio) == (2, 48000, pytest.approx(120))
    assert out.cost_usd == pytest.approx(1.20)
    assert costs.entries()[0].model == ELEVEN


def test_pcm_channel_count_follows_the_duration():
    mono = pcm_to_wav(bytes(16000 * 2 * 10), 16000, 10)
    assert wav_info(mono) == (1, 16000, pytest.approx(10))
    stereo = pcm_to_wav(bytes(16000 * 4 * 10 + 3), 16000, 10)  # stray bytes are dropped
    assert wav_info(stereo) == (2, 16000, pytest.approx(10))


def test_elevenlabs_wav_is_kept_as_is(config, tmp_path):
    gen, _, _ = make_eleven(config, tmp_path, b"RIFF....WAVE")
    out = gen.generate(MusicRequest(prompt="x", duration_s=120), step="generate")
    assert out.audio == b"RIFF....WAVE" and out.format == "wav"
