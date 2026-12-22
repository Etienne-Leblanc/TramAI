"""Background generation of a whole soundtrack, started from the player after confirmation."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from trame.config import Config
from trame.pipeline import RunContext, Step, run_pipeline
from trame.steps import STEPS


@dataclass
class Job:
    book_id: str
    music_model: str
    thread: threading.Thread
    themes: bool = False
    error: str | None = None
    done: bool = False


Runner = Callable[[RunContext], None]


def run_all_steps(ctx: RunContext) -> None:
    run_pipeline(ctx, None, STEPS)


class Jobs:
    """At most one generation per book at a time. Steps skip outputs that exist,
    so a failed run can be restarted without paying twice."""

    def __init__(self, config: Config, runner: Runner = run_all_steps) -> None:
        self.config = config
        self.runner = runner
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def start(self, book_id: str, music_model: str | None = None, themes: bool | None = None) -> bool:
        """Start a generation; False if one is already running for this book.

        `music_model` is a key of [music.models]; `themes` turns the melodic themes on or off.
        The configured default if None.
        """
        with self._lock:
            job = self._jobs.get(book_id)
            if job and not job.done:
                return False
            config = self.config.with_music_model(music_model) if music_model else self.config
            config = config if themes is None else config.with_themes(themes)
            thread = threading.Thread(
                target=self._run, args=(book_id, config), daemon=True, name=f"generate-{book_id}"
            )
            self._jobs[book_id] = Job(book_id, config.music.model, thread, config.uses_themes)
            thread.start()
            return True

    def _run(self, book_id: str, config: Config) -> None:
        job = self._jobs[book_id]
        try:
            self.runner(RunContext(book_id=book_id, config=config))
        except Exception as e:  # shown to the user; the thread must not die silently
            job.error = f"{type(e).__name__}: {e}"
        finally:
            job.done = True

    def get(self, book_id: str) -> Job | None:
        return self._jobs.get(book_id)

    def running(self, book_id: str) -> bool:
        job = self._jobs.get(book_id)
        return bool(job and not job.done)


def step_progress(config: Config, book_id: str, steps: list[Step] = STEPS) -> list[tuple[str, int, int]]:
    """(step, units done, units expected) for each step, read from disk.

    A unit is one output name: chapter_01.wav and chapter_01.json are one track.
    """
    ctx = RunContext(book_id=book_id, config=config)
    progress = []
    for step in steps:
        if not step.enabled(ctx):
            continue
        try:
            outputs = step.outputs(ctx)
        except Exception:
            outputs = []
        units: dict[Path, bool] = {}
        for path in outputs:
            key = path.with_suffix("")
            units[key] = units.get(key, True) and path.exists()
        progress.append((step.name, sum(units.values()), len(units)))
    return progress


def percent_done(progress: list[tuple[str, int, int]]) -> int:
    """Share of all units done, every step's units counting the same."""
    total = sum(t for _, _, t in progress)
    return round(100 * sum(d for _, d, _ in progress) / total) if total else 0
