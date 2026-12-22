"""Cost journal: one JSON line per paid API call in runs/<book_id>/costs.jsonl."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from trame.config import LLMPricing

COSTS_FILENAME = "costs.jsonl"


class CostEntry(BaseModel):
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    step: str
    kind: Literal["llm", "music"]
    model: str
    input_tokens: int = 0  # uncached input
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0  # thinking included
    generations: int = 0
    audio_seconds: float = 0.0
    cost_usd: float


CACHE_WRITE_FACTOR = 1.25  # 5-minute cache writes
CACHE_READ_FACTOR = 0.1


def llm_cost(
    pricing: LLMPricing, input_tokens: int, output_tokens: int, cache_write_tokens: int = 0, cache_read_tokens: int = 0
) -> float:
    effective_input = input_tokens + cache_write_tokens * CACHE_WRITE_FACTOR + cache_read_tokens * CACHE_READ_FACTOR
    return (effective_input * pricing.input_per_mtok + output_tokens * pricing.output_per_mtok) / 1_000_000


def music_cost(price_per_generation: float, generations: int) -> float:
    return price_per_generation * generations


class CostLog:
    """Append-only journal of API costs for one book."""

    def __init__(self, run_dir: Path) -> None:
        self.path = run_dir / COSTS_FILENAME

    def record(self, entry: CostEntry) -> CostEntry:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(entry.model_dump_json() + "\n")
        return entry

    def record_llm(
        self,
        step: str,
        model: str,
        pricing: LLMPricing,
        input_tokens: int,
        output_tokens: int,
        cache_write_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> CostEntry:
        return self.record(
            CostEntry(
                step=step,
                kind="llm",
                model=model,
                input_tokens=input_tokens,
                cache_write_tokens=cache_write_tokens,
                cache_read_tokens=cache_read_tokens,
                output_tokens=output_tokens,
                cost_usd=llm_cost(pricing, input_tokens, output_tokens, cache_write_tokens, cache_read_tokens),
            )
        )

    def record_music(
        self, step: str, model: str, price_per_generation: float, generations: int, audio_seconds: float
    ) -> CostEntry:
        return self.record(
            CostEntry(
                step=step,
                kind="music",
                model=model,
                generations=generations,
                audio_seconds=audio_seconds,
                cost_usd=music_cost(price_per_generation, generations),
            )
        )

    def entries(self) -> list[CostEntry]:
        if not self.path.is_file():
            return []
        with self.path.open(encoding="utf-8") as f:
            return [CostEntry.model_validate_json(line) for line in f if line.strip()]

    def total(self) -> float:
        return sum(e.cost_usd for e in self.entries())

    def total_by_step(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for e in self.entries():
            totals[e.step] = totals.get(e.step, 0.0) + e.cost_usd
        return totals
