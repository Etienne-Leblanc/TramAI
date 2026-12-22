"""Load config.toml and the API keys from .env."""

from __future__ import annotations

import math
import os
import tomllib
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, model_validator

DEFAULT_CONFIG_PATH = Path("config.toml")
DEFAULT_ENV_PATH = Path(".env")

ANTHROPIC_KEY_NAME = "TRAME_ANTHROPIC_API_KEY"
FAL_KEY_NAME = "FAL_KEY"


class ConfigError(Exception):
    """Raised when the configuration or a required secret is missing or invalid."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PathsConfig(_Strict):
    books_dir: Path
    runs_dir: Path
    prompts_dir: Path


class SegmentConfig(_Strict):
    min_chapter_words: int
    arbiter: bool = False  # ask the LLM arbiter when the code is unsure (paid, under 0.01 USD a book)


class LLMPricing(_Strict):
    input_per_mtok: float
    output_per_mtok: float


Effort = Literal["low", "medium", "high", "xhigh", "max"]


class LLMConfig(_Strict):
    max_tokens: int
    max_tokens_by_step: dict[str, int] = {}  # steps that need more than max_tokens
    models: dict[str, str]
    effort: dict[str, Effort]
    fallbacks: dict[str, str] = {}
    pricing: dict[str, LLMPricing]

    def effort_for(self, step: str) -> Effort:
        try:
            return self.effort[step]
        except KeyError:
            raise ConfigError(f"No effort configured for step '{step}' in [llm.effort]") from None

    def max_tokens_for(self, step: str) -> int:
        return self.max_tokens_by_step.get(step, self.max_tokens)

    def fallback_for(self, model: str) -> str | None:
        return self.fallbacks.get(model)

    def model_for(self, step: str) -> str:
        try:
            return self.models[step]
        except KeyError:
            raise ConfigError(f"No LLM model configured for step '{step}' in [llm.models]") from None

    def pricing_for(self, model: str) -> LLMPricing:
        try:
            return self.pricing[model]
        except KeyError:
            raise ConfigError(f"No pricing configured for model '{model}' in [llm.pricing]") from None


class MusicPlanConfig(_Strict):
    tempo_min_bpm: int
    tempo_max_bpm: int
    arousal_ceiling: float
    max_prompt_words: int
    base_negative_prompt: str


class MusicModelConfig(_Strict):
    label: str  # shown in the player
    api: Literal["stable-audio", "elevenlabs"] = "stable-audio"
    text_to_audio: str
    inpainting: str | None = None
    audio_to_audio: str | None = None  # same model, starting from an audio guide
    price_per_guided_generation: float | None = None
    price_per_generation: float | None = None  # flat price per track...
    price_per_minute: float | None = None  # ...or per started minute of output
    duration_s: float | None = None  # overrides [music] duration_s
    output_format: str | None = None  # overrides [music] output_format
    loop_trim_end_s: float | None = None  # overrides [loop] trim_end_s for this model's tracks

    @model_validator(mode="after")
    def _one_price(self) -> MusicModelConfig:
        if (self.price_per_generation is None) == (self.price_per_minute is None):
            raise ValueError("set exactly one of price_per_generation and price_per_minute")
        if (self.audio_to_audio is None) != (self.price_per_guided_generation is None):
            raise ValueError("audio_to_audio and price_per_guided_generation go together")
        return self

    def price_for(self, duration_s: float) -> float:
        """USD for one track of this duration."""
        if self.price_per_minute is not None:
            return math.ceil(duration_s / 60 - 1e-9) * self.price_per_minute
        return self.price_per_generation


class MusicConfig(_Strict):
    model: str
    duration_s: float
    output_format: str
    enable_prompt_expansion: bool
    num_inference_steps: int
    seed: int | None = None
    models: dict[str, MusicModelConfig]

    @model_validator(mode="after")
    def _known_model(self) -> MusicConfig:
        if self.model not in self.models:
            raise ValueError(f"music model '{self.model}' is not defined in [music.models]")
        return self

    @property
    def active(self) -> MusicModelConfig:
        return self.models[self.model]

    @property
    def active_duration_s(self) -> float:
        return self.active.duration_s or self.duration_s

    @property
    def active_output_format(self) -> str:
        return self.active.output_format or self.output_format

    def track_price(self) -> float:
        """USD for one track with the active model."""
        return self.active.price_for(self.active_duration_s)


class LoopConfig(_Strict):
    beats_per_bar: int
    trim_start_s: float
    trim_end_s: float
    crossfade_s: float
    snap_window_s: float


class ThemesConfig(_Strict):
    enabled: bool
    main_theme_bars: int
    motif_min_bars: int
    motif_max_bars: int
    max_motifs: int
    variation_min_bars: int
    variation_max_bars: int
    pause_bars: int
    solo_noise: float  # 0 keeps the guide as it is, 1 ignores it
    solo_track_s: float
    solo_max_s: float
    solo_min_heard: float
    solo_min_harmony: float
    final_noise: float
    min_loop_s: float


class EstimateConfig(_Strict):
    tokens_per_word: float
    summary_overhead_tokens: int
    summary_output_tokens: int
    book_analysis_base_tokens: int
    book_analysis_tokens_per_chapter: int
    book_analysis_output_tokens: int
    chapter_analysis_overhead_tokens: int
    chapter_analysis_tokens_per_previous_chapter: int
    chapter_analysis_output_tokens: int
    music_bible_base_tokens: int
    music_bible_tokens_per_chapter: int
    music_bible_output_tokens: int
    music_bible_output_tokens_per_chapter: int
    chapter_plan_input_tokens: int
    chapter_plan_output_tokens: int
    chapter_plan_attempts: float
    themes_base_tokens: int
    themes_tokens_per_chapter: int
    themes_output_tokens: int
    theme_variations_input_tokens: int
    theme_variations_output_tokens: int
    theme_attempts: float
    solo_instruments: int
    solo_seconds_per_chapter: float


class Config(_Strict):
    paths: PathsConfig
    segment: SegmentConfig
    llm: LLMConfig
    music_plan: MusicPlanConfig
    music: MusicConfig
    loop: LoopConfig
    themes: ThemesConfig
    estimate: EstimateConfig

    def loop_trim_end_s(self, music_model: str) -> float:
        """Seconds skipped at the end of a track before cutting the loop, for the model that made it."""
        model = self.music.models.get(music_model)
        if model and model.loop_trim_end_s is not None:
            return model.loop_trim_end_s
        return self.loop.trim_end_s

    def with_music_model(self, name: str) -> Config:
        """The same config with another music model from [music.models]."""
        if name not in self.music.models:
            raise ConfigError(f"Music model '{name}' is not defined in [music.models]")
        return self.model_copy(update={"music": self.music.model_copy(update={"model": name})})

    def with_themes(self, enabled: bool) -> Config:
        """The same config with the melodic themes on or off."""
        return self.model_copy(update={"themes": self.themes.model_copy(update={"enabled": enabled})})

    @property
    def uses_themes(self) -> bool:
        """Themes are on, and the music model can follow an audio guide."""
        return self.themes.enabled and self.music.active.audio_to_audio is not None

    def run_dir(self, book_id: str) -> Path:
        return self.paths.runs_dir / book_id

    def book_path(self, book_id: str) -> Path:
        return self.paths.books_dir / f"{book_id}.txt"


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> Config:
    """Read and validate config.toml."""
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    with path.open("rb") as f:
        data = tomllib.load(f)
    try:
        return Config.model_validate(data)
    except ValueError as e:
        raise ConfigError(f"Invalid config file {path}:\n{e}") from e


def get_secret(name: str, env_path: Path = DEFAULT_ENV_PATH) -> str:
    """Return a secret from .env (preferred) or the process environment.

    .env is read without modifying os.environ, so keys never leak into
    the environment of child processes.
    """
    value = dotenv_values(env_path).get(name) if env_path.is_file() else None
    if not value:
        value = os.environ.get(name)
    if not value:
        raise ConfigError(f"Missing secret {name}: add it to {env_path} (see .env.example)")
    return value
