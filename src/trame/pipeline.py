"""Pipeline orchestration and on-disk caching of steps.

A step reads its inputs from disk and writes its outputs to runs/<book_id>/.
If every output already exists, the step is skipped unless --force is given.
Steps that produce one output per chapter should call ``ctx.needs(path)``
for each item, so that a partial run never pays twice for the same output.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from trame.config import Config
from trame.costs import CostLog


class PipelineError(Exception):
    """Raised for invalid pipeline arguments (unknown step, bad chapter range...)."""


@dataclass
class RunContext:
    book_id: str
    config: Config
    chapters: list[int] | None = None  # None means every chapter
    force: bool = False

    @property
    def run_dir(self) -> Path:
        return self.config.run_dir(self.book_id)

    @property
    def costs(self) -> CostLog:
        return CostLog(self.run_dir)

    def wants_chapter(self, number: int) -> bool:
        return self.chapters is None or number in self.chapters

    def needs(self, path: Path) -> bool:
        """True if this output must be (re)computed."""
        return self.force or not path.exists()


@dataclass(frozen=True)
class Step:
    name: str
    outputs: Callable[[RunContext], list[Path]]
    run: Callable[[RunContext], None]
    enabled: Callable[[RunContext], bool] = lambda ctx: True  # False: this book does without it


class StepStatus(Enum):
    RAN = "ran"
    SKIPPED = "skipped"


def run_step(step: Step, ctx: RunContext) -> StepStatus:
    if not step.enabled(ctx):
        return StepStatus.SKIPPED
    outputs = step.outputs(ctx)
    if outputs and not ctx.force and all(p.exists() for p in outputs):
        return StepStatus.SKIPPED
    ctx.run_dir.mkdir(parents=True, exist_ok=True)
    step.run(ctx)
    return StepStatus.RAN


def select_steps(names: list[str] | None, registry: list[Step]) -> list[Step]:
    """Return the requested steps in pipeline order (all of them if names is None)."""
    if names is None:
        return list(registry)
    known = {s.name for s in registry}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise PipelineError(
            f"Unknown step(s): {', '.join(unknown)}. Known steps: {', '.join(s.name for s in registry)}"
        )
    wanted = set(names)
    return [s for s in registry if s.name in wanted]


def run_pipeline(ctx: RunContext, step_names: list[str] | None, registry: list[Step]) -> dict[str, StepStatus]:
    return {step.name: run_step(step, ctx) for step in select_steps(step_names, registry)}


def parse_chapters(spec: str) -> list[int]:
    """Parse a chapter selection such as '1-5', '3' or '1-3,7,9-10'."""
    chapters: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            raise PipelineError(f"Invalid chapter selection: {spec!r}")
        start_s, sep, end_s = part.partition("-")
        try:
            start = int(start_s)
            end = int(end_s) if sep else start
        except ValueError:
            raise PipelineError(f"Invalid chapter selection: {spec!r}") from None
        if start < 1 or end < start:
            raise PipelineError(f"Invalid chapter range {part!r} in {spec!r}")
        chapters.update(range(start, end + 1))
    return sorted(chapters)


def parse_steps(spec: str) -> list[str]:
    names = [s.strip() for s in spec.split(",") if s.strip()]
    if not names:
        raise PipelineError(f"Invalid step selection: {spec!r}")
    return names


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Write a file so that it either exists complete or not at all.

    A crash mid-write must never leave a partial output that the cache
    would later mistake for a finished one.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_text_atomic(path: Path, text: str) -> None:
    write_bytes_atomic(path, text.encode("utf-8"))
