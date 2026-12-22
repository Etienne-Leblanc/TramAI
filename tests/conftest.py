from pathlib import Path

import pytest

from trame.config import Config, load_config

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config.toml"


@pytest.fixture
def config(tmp_path) -> Config:
    """The repo config, with every path redirected into tmp_path."""
    base = load_config(REPO_CONFIG)
    paths = base.paths.model_copy(
        update={
            "books_dir": tmp_path / "books",
            "runs_dir": tmp_path / "runs",
            "prompts_dir": tmp_path / "prompts",
        }
    )
    # The segmentation arbiter is paid: off, unless a test turns it on with a fake LLM.
    segment = base.segment.model_copy(update={"arbiter": False})
    # So are the melodic themes: a test turns them on with config.with_themes(True).
    return base.model_copy(update={"paths": paths, "segment": segment}).with_themes(False)


@pytest.fixture(autouse=True)
def no_paid_client(monkeypatch):
    """Tests never call a paid API: the real client of the arbiter and of the themes is never built."""

    def refuse(*args, **kwargs):
        raise RuntimeError("No paid API call in tests")

    monkeypatch.setattr("trame.segment_arbiter.make_llm_client", refuse)
    monkeypatch.setattr("trame.steps.s4c_themes.make_llm_client", refuse)
    monkeypatch.setattr("trame.steps.s4d_theme_variations.make_llm_client", refuse)
    monkeypatch.setattr("trame.steps.s4e_theme_solos.make_music_generator", refuse)
