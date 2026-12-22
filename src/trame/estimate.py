"""Cost estimate of a whole soundtrack, shown before the user confirms a generation."""

from __future__ import annotations

import math
from dataclasses import dataclass

from trame.config import Config
from trame.costs import llm_cost
from trame.schemas import ChapterIndex
from trame.steps import (
    s2a_summaries,
    s2b_book_analysis,
    s3_chapter_analysis,
    s4a_music_bible,
    s4b_chapter_plans,
    s4c_themes,
    s4d_theme_variations,
)
from trame.theme_guide import MIN_TAKES


@dataclass(frozen=True)
class CostEstimate:
    chapters: int
    words: int
    llm_calls: int
    generations: int  # tracks of the chapters
    solo_tracks: int  # tracks of one instrument alone, for the melodic themes
    llm_usd: float
    audio_usd: float

    @property
    def total_usd(self) -> float:
        return self.llm_usd + self.audio_usd


def estimate_cost(config: Config, index: ChapterIndex) -> CostEstimate:
    """Upper-bound-ish estimate for every step of the book, from its word counts.

    Audio is priced with the active music model (see Config.with_music_model), and the
    melodic themes are counted if this config uses them (see Config.with_themes).
    """
    e = config.estimate
    words = [c.word_count for c in index.chapters]
    n = len(words)

    def cost(step: str, input_tokens: float, output_tokens: float) -> float:
        pricing = config.llm.pricing_for(config.llm.model_for(step))
        return llm_cost(pricing, input_tokens=round(input_tokens), output_tokens=round(output_tokens))

    llm = sum(
        cost(s2a_summaries.NAME, e.tokens_per_word * w + e.summary_overhead_tokens, e.summary_output_tokens)
        for w in words
    )
    llm += cost(
        s2b_book_analysis.NAME,
        e.book_analysis_base_tokens + e.book_analysis_tokens_per_chapter * n,
        e.book_analysis_output_tokens,
    )
    llm += sum(
        cost(
            s3_chapter_analysis.NAME,
            e.tokens_per_word * w + e.chapter_analysis_overhead_tokens + e.chapter_analysis_tokens_per_previous_chapter * i,
            e.chapter_analysis_output_tokens,
        )
        for i, w in enumerate(words)
    )
    llm += cost(
        s4a_music_bible.NAME,
        e.music_bible_base_tokens + e.music_bible_tokens_per_chapter * n,
        e.music_bible_output_tokens + e.music_bible_output_tokens_per_chapter * n,
    )
    llm += n * e.chapter_plan_attempts * cost(
        s4b_chapter_plans.NAME, e.chapter_plan_input_tokens, e.chapter_plan_output_tokens
    )
    calls = n + 1 + n + 1 + round(n * e.chapter_plan_attempts)
    solos, audio = 0, n * config.music.track_price()
    if config.uses_themes:
        llm += e.theme_attempts * cost(
            s4c_themes.NAME, e.themes_base_tokens + e.themes_tokens_per_chapter * n, e.themes_output_tokens
        )
        llm += n * e.theme_attempts * cost(
            s4d_theme_variations.NAME, e.theme_variations_input_tokens, e.theme_variations_output_tokens
        )
        calls += round((n + 1) * e.theme_attempts)
        # A track holds the passages of its instrument at least MIN_TAKES times, and its end is seldom full.
        full = n * e.solo_seconds_per_chapter / (config.themes.solo_max_s / MIN_TAKES)
        solos = max(e.solo_instruments, math.ceil(full + e.solo_instruments / 2))
        audio = (n + solos) * config.music.active.price_per_guided_generation
    return CostEstimate(
        chapters=n,
        words=sum(words),
        llm_calls=calls,
        generations=n,
        solo_tracks=solos,
        llm_usd=llm,
        audio_usd=audio,
    )
