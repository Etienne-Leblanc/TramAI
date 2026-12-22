"""Pipeline steps, in execution order."""

from trame.pipeline import Step
from trame.steps import (
    s1_segment,
    s2a_summaries,
    s2b_book_analysis,
    s3_chapter_analysis,
    s4a_music_bible,
    s4b_chapter_plans,
    s4c_themes,
    s4d_theme_variations,
    s4e_theme_solos,
    s5_generate,
    s6_loop,
)

STEPS: list[Step] = [
    s1_segment.STEP,
    s2a_summaries.STEP,
    s2b_book_analysis.STEP,
    s3_chapter_analysis.STEP,
    s4a_music_bible.STEP,
    s4b_chapter_plans.STEP,
    s4c_themes.STEP,
    s4d_theme_variations.STEP,
    s4e_theme_solos.STEP,
    s5_generate.STEP,
    s6_loop.STEP,
]
