from pathlib import Path

import pytest

from trame.config import ConfigError, get_secret, load_config

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config.toml"


def test_repo_config_loads():
    config = load_config(REPO_CONFIG)
    assert config.llm.model_for("summaries") == "claude-haiku-5-5"
    assert config.llm.model_for("chapter_analysis") == "claude-sonnet-5-5"
    assert config.music.output_format == "wav"
    assert config.music.enable_prompt_expansion is False
    assert config.music.active.price_per_generation == pytest.approx(0.0376)
    for model in config.llm.models.values():
        config.llm.pricing_for(model)  # every configured model has a price


def test_music_models_and_prices():
    config = load_config(REPO_CONFIG)
    assert config.music.track_price() == pytest.approx(0.0376)
    assert config.music.active_duration_s == 170
    eleven = config.with_music_model("elevenlabs-music-2-5")
    assert eleven.music.active.api == "elevenlabs"
    assert eleven.music.active_duration_s == 120
    assert eleven.music.active_output_format == "pcm_48000"
    assert eleven.music.track_price() == pytest.approx(1.20)  # two whole minutes
    assert eleven.music.active.price_for(121) == pytest.approx(1.80)  # a started minute is billed
    assert config.music.model == "stable-audio-3-medium"  # the original is unchanged
    with pytest.raises(ConfigError, match="nope"):
        config.with_music_model("nope")


def test_unknown_default_music_model_is_rejected(tmp_path):
    bad = tmp_path / "config.toml"
    text = REPO_CONFIG.read_text(encoding="utf-8").replace(
        'model = "stable-audio-3-medium"', 'model = "nope"', 1
    )
    bad.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="nope"):
        load_config(bad)


def test_missing_config_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.toml")


def test_unknown_key_is_rejected(tmp_path):
    bad = tmp_path / "config.toml"
    bad.write_text(REPO_CONFIG.read_text(encoding="utf-8") + "\n[surprise]\nx = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Invalid config"):
        load_config(bad)


def test_unknown_step_model(tmp_path):
    config = load_config(REPO_CONFIG)
    with pytest.raises(ConfigError, match="no_such_step"):
        config.llm.model_for("no_such_step")


def test_get_secret_from_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("TRAME_TEST_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("TRAME_TEST_KEY=abc123\n", encoding="utf-8")
    assert get_secret("TRAME_TEST_KEY", env) == "abc123"


def test_get_secret_falls_back_to_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAME_TEST_KEY", "from-env")
    assert get_secret("TRAME_TEST_KEY", tmp_path / ".env") == "from-env"


def test_get_secret_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("TRAME_TEST_KEY", raising=False)
    (tmp_path / ".env").write_text("TRAME_TEST_KEY=\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Missing secret TRAME_TEST_KEY"):
        get_secret("TRAME_TEST_KEY", tmp_path / ".env")
