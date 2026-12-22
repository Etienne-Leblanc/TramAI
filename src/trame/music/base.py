"""MusicGenerator interface. Step code only talks to this, never to a SDK."""

from __future__ import annotations

from abc import ABC, abstractmethod

from pydantic import BaseModel, Field, model_validator


class MusicRequest(BaseModel):
    prompt: str = Field(min_length=1)
    negative_prompt: str = ""
    duration_s: float = Field(gt=0)
    seed: int | None = None
    guide: bytes | None = None  # WAV that the model transforms, instead of starting from noise
    guide_noise: float | None = Field(default=None, ge=0, le=1)  # 0 keeps the guide as it is, 1 ignores it

    @model_validator(mode="after")
    def _guide_with_noise(self) -> MusicRequest:
        if (self.guide is None) != (self.guide_noise is None):
            raise ValueError("guide and guide_noise go together")
        return self


class GeneratedAudio(BaseModel):
    audio: bytes  # encoded file (WAV by default)
    format: str
    model: str
    seed: int | None
    generation_time_s: float
    cost_usd: float


class MusicGenerator(ABC):
    supports_negative_prompt = True  # False: the model has no such parameter
    @abstractmethod
    def generate(self, request: MusicRequest, *, step: str) -> GeneratedAudio:
        """Text to audio. Every call is a paid call and is logged under `step`."""

    def inpaint(self, *args, **kwargs) -> GeneratedAudio:
        """Regenerate a masked region (loop seam repair). Milestone 3."""
        raise NotImplementedError("inpaint is planned for milestone 3")
