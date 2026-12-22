"""Reference prompts: generate them once, measure them, listen to them."""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from trame.audio_metrics import AudioMetrics, measure
from trame.music import MusicGenerator, MusicRequest
from trame.pipeline import PipelineError, write_bytes_atomic, write_text_atomic

REFERENCE_FILE = "reference_music.toml"
REFERENCE_BOOK_ID = "_reference"
STEP_NAME = "reference"


class ReferencePrompt(BaseModel):
    id: str
    mood: str
    bpm: float
    prompt: str


class ReferenceSet(BaseModel):
    seed: int | None = None
    duration_s: float
    negative_prompt: str
    prompts: list[ReferencePrompt] = Field(min_length=1)

    def select(self, ids: list[str] | None) -> list[ReferencePrompt]:
        if ids is None:
            return list(self.prompts)
        known = {p.id for p in self.prompts}
        unknown = [i for i in ids if i not in known]
        if unknown:
            raise PipelineError(f"Unknown reference id(s): {', '.join(unknown)}. Known: {', '.join(sorted(known))}")
        return [p for p in self.prompts if p.id in ids]


class ReferenceResult(BaseModel):
    id: str
    mood: str
    prompt: str
    negative_prompt: str
    requested_bpm: float
    requested_duration_s: float
    requested_seed: int | None
    seed: int | None
    model: str
    generation_time_s: float
    cost_usd: float
    metrics: AudioMetrics | None = None  # filled after the paid data is safely on disk
    created: datetime


def load_reference_set(prompts_dir: Path) -> ReferenceSet:
    with (prompts_dir / REFERENCE_FILE).open("rb") as f:
        return ReferenceSet.model_validate(tomllib.load(f))


def paths(out_dir: Path, ref: ReferencePrompt) -> tuple[Path, Path]:
    return out_dir / f"{ref.id}.wav", out_dir / f"{ref.id}.json"


def pending(refs: list[ReferencePrompt], out_dir: Path, force: bool) -> list[ReferencePrompt]:
    """References that need a (paid) generation."""
    return [r for r in refs if force or not all(p.exists() for p in paths(out_dir, r))]


def generate_one(ref: ReferencePrompt, ref_set: ReferenceSet, generator: MusicGenerator, out_dir: Path) -> ReferenceResult:
    request = MusicRequest(
        prompt=ref.prompt,
        negative_prompt=ref_set.negative_prompt,
        duration_s=ref_set.duration_s,
        seed=ref_set.seed,
    )
    out = generator.generate(request, step=STEP_NAME)
    wav_path, json_path = paths(out_dir, ref)
    # Save everything we paid for before measuring, which could fail.
    write_bytes_atomic(wav_path, out.audio)
    result = ReferenceResult(
        id=ref.id,
        mood=ref.mood,
        prompt=ref.prompt,
        negative_prompt=ref_set.negative_prompt,
        requested_bpm=ref.bpm,
        requested_duration_s=ref_set.duration_s,
        requested_seed=ref_set.seed,
        seed=out.seed,
        model=out.model,
        generation_time_s=out.generation_time_s,
        cost_usd=out.cost_usd,
        created=datetime.now(UTC),
    )
    write_text_atomic(json_path, result.model_dump_json(indent=2))
    return ensure_metrics(out_dir, ref, result)


def ensure_metrics(out_dir: Path, ref: ReferencePrompt, result: ReferenceResult) -> ReferenceResult:
    """Measure the saved audio if not done yet (free: no API call)."""
    if result.metrics is not None:
        return result
    wav_path, json_path = paths(out_dir, ref)
    result = result.model_copy(update={"metrics": measure(wav_path.read_bytes())})
    write_text_atomic(json_path, result.model_dump_json(indent=2))
    return result


def load_result(out_dir: Path, ref: ReferencePrompt) -> ReferenceResult:
    result = ReferenceResult.model_validate_json(paths(out_dir, ref)[1].read_text(encoding="utf-8"))
    return ensure_metrics(out_dir, ref, result)
