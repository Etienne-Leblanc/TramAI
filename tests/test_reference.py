import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from typer.testing import CliRunner

from trame import cli, reference
from trame.costs import CostLog
from trame.music.base import GeneratedAudio, MusicGenerator
from trame.pipeline import PipelineError

REPO_PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
REPO_CONFIG = Path(__file__).resolve().parents[1] / "config.toml"


def click_track(bpm: float, seconds: float = 12.0, sr: int = 22050) -> bytes:
    """A WAV with a short click on every beat."""
    y = np.zeros(int(seconds * sr), dtype=np.float32)
    for t in np.arange(0, seconds, 60 / bpm):
        i = int(t * sr)
        y[i : i + 200] = 0.9
    buf = io.BytesIO()
    sf.write(buf, y, sr, format="WAV")
    return buf.getvalue()


class FakeGenerator(MusicGenerator):
    def __init__(self, costs: CostLog | None = None):
        self.requests = []
        self.costs = costs

    def generate(self, request, *, step):
        self.requests.append(request)
        if self.costs:
            self.costs.record_music(step, "fake", 0.0376, 1, request.duration_s)
        return GeneratedAudio(
            audio=click_track(120), format="wav", model="fake", seed=7, generation_time_s=1.5, cost_usd=0.0376
        )


def test_repo_reference_set_matches_plan():
    ref_set = reference.load_reference_set(REPO_PROMPTS)
    assert [p.id for p in ref_set.prompts] == ["A", "B", "C"]
    assert [p.bpm for p in ref_set.prompts] == [72, 68, 80]
    assert "vocals" in ref_set.negative_prompt
    for p in ref_set.prompts:
        assert f"{p.bpm:.0f} BPM" in p.prompt


def test_select_ids():
    ref_set = reference.load_reference_set(REPO_PROMPTS)
    assert [p.id for p in ref_set.select(["C", "A"])] == ["A", "C"]
    with pytest.raises(PipelineError, match="Z"):
        ref_set.select(["Z"])


def test_generate_one_writes_wav_and_metadata(tmp_path):
    ref_set = reference.load_reference_set(REPO_PROMPTS)
    ref = ref_set.prompts[0]
    gen = FakeGenerator()

    res = reference.generate_one(ref, ref_set, gen, tmp_path)

    req = gen.requests[0]
    assert (req.prompt, req.negative_prompt, req.duration_s, req.seed) == (
        ref.prompt, ref_set.negative_prompt, 170, 42,
    )
    wav, meta = reference.paths(tmp_path, ref)
    assert wav.read_bytes()[:4] == b"RIFF"
    assert reference.load_result(tmp_path, ref) == res
    assert res.metrics.duration_s == pytest.approx(12.0)
    assert res.metrics.detected_bpm == pytest.approx(120, rel=0.05)


def test_pending_and_force(tmp_path):
    ref_set = reference.load_reference_set(REPO_PROMPTS)
    reference.generate_one(ref_set.prompts[0], ref_set, FakeGenerator(), tmp_path)
    assert [r.id for r in reference.pending(ref_set.prompts, tmp_path, force=False)] == ["B", "C"]
    assert len(reference.pending(ref_set.prompts, tmp_path, force=True)) == 3


def test_missing_metrics_are_measured_for_free(tmp_path):
    ref_set = reference.load_reference_set(REPO_PROMPTS)
    ref = ref_set.prompts[0]
    res = reference.generate_one(ref, ref_set, FakeGenerator(), tmp_path)
    meta = reference.paths(tmp_path, ref)[1]
    meta.write_text(res.model_copy(update={"metrics": None}).model_dump_json(), encoding="utf-8")
    assert reference.load_result(tmp_path, ref).metrics is not None


def test_cli_reference(tmp_path, monkeypatch):
    text = REPO_CONFIG.read_text(encoding="utf-8")
    text = text.replace('runs_dir = "runs"', f'runs_dir = "{(tmp_path / "runs").as_posix()}"')
    text = text.replace('prompts_dir = "prompts"', f'prompts_dir = "{REPO_PROMPTS.as_posix()}"')
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(text, encoding="utf-8")

    made = []

    def fake_factory(config, costs):
        made.append(FakeGenerator(costs))
        return made[-1]

    monkeypatch.setattr(cli, "make_music_generator", fake_factory)
    runner = CliRunner()

    # Declining the confirmation makes no call.
    result = runner.invoke(cli.app, ["reference", "--ids", "A", "--config", str(cfg_path)], input="n\n")
    assert result.exit_code == 1
    assert "1 paid generation(s)" in result.output
    assert made == []

    result = runner.invoke(cli.app, ["reference", "--ids", "A,B", "--yes", "--config", str(cfg_path)])
    assert result.exit_code == 0, result.output
    assert len(made[0].requests) == 2
    assert "Total reference cost so far: $0.0752" in result.output

    # Second run: everything cached, no generator built.
    result = runner.invoke(cli.app, ["reference", "--ids", "A,B", "--config", str(cfg_path)])
    assert result.exit_code == 0, result.output
    assert "paid generation" not in result.output
    assert len(made) == 1
