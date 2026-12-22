import pytest

from trame.config import LLMPricing
from trame.costs import CostLog, llm_cost, music_cost

SONNET = LLMPricing(input_per_mtok=2.0, output_per_mtok=10.0)


def test_llm_cost():
    assert llm_cost(SONNET, 1_000_000, 0) == pytest.approx(2.0)
    assert llm_cost(SONNET, 10_000, 2_000) == pytest.approx(0.02 + 0.02)


def test_music_cost():
    assert music_cost(0.0376, 3) == pytest.approx(0.1128)


def test_empty_log(tmp_path):
    log = CostLog(tmp_path / "book")
    assert log.entries() == []
    assert log.total() == 0.0


def test_record_and_totals(tmp_path):
    log = CostLog(tmp_path / "book")
    log.record_llm("chapter_analysis", "claude-sonnet-5-5", SONNET, 10_000, 2_000)
    log.record_llm("chapter_analysis", "claude-sonnet-5-5", SONNET, 10_000, 2_000)
    log.record_music("generate", "stable-audio-3-medium", 0.0376, 1, 170.0)

    assert log.path.is_file()
    assert len(log.path.read_text(encoding="utf-8").splitlines()) == 3

    entries = log.entries()
    assert [e.kind for e in entries] == ["llm", "llm", "music"]
    assert entries[2].audio_seconds == 170.0
    assert log.total() == pytest.approx(0.08 + 0.0376)
    assert log.total_by_step() == pytest.approx({"chapter_analysis": 0.08, "generate": 0.0376})
