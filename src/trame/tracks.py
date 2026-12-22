"""What the tracks already generated for a book decide for the next ones."""

from __future__ import annotations

from pathlib import Path

from trame.pipeline import PipelineError, RunContext
from trame.schemas import GeneratedTrack

AUDIO_DIR = "audio"
LOOP_DIR = "loops"
COMPRESSED = (".flac", ".ogg")  # formats of the tracks in a packaged copy (see package.py)


def audio_file(wav: Path) -> Path:
    """The track itself, or its compressed copy in a packaged application."""
    return next((p for p in (wav, *(wav.with_suffix(s) for s in COMPRESSED)) if p.is_file()), wav)


def check_not_packaged(ctx: RunContext) -> None:
    """A packaged soundtrack comes without its working files: running it again would pay for
    everything a second time."""
    if not ctx.force and any(p.suffix in COMPRESSED for p in (ctx.run_dir / LOOP_DIR).glob("chapter_*")):
        raise PipelineError(
            f"The soundtrack of '{ctx.book_id}' is a finished example, delivered without its working files. "
            "Generate another book, or pay for this one again with --force."
        )


def first_track(ctx: RunContext) -> GeneratedTrack | None:
    for meta in sorted((ctx.run_dir / AUDIO_DIR).glob("chapter_*.json")):
        return GeneratedTrack.model_validate_json(meta.read_text(encoding="utf-8"))
    return None


def uses_themes(ctx: RunContext) -> bool:
    """Does this soundtrack follow melodic themes?

    A book keeps the way its first tracks were made: running a finished book again must
    never pay for themes it does not have. Otherwise the config decides.
    """
    made_again = ctx.force and ctx.chapters is None
    track = None if made_again else first_track(ctx)
    return track.guide is not None if track else ctx.config.uses_themes
