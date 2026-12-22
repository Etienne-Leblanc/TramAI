"""Segmentation measured against a reference corpus (data/segmentation_expected.toml).

Each book of the corpus has an expected number of units and two markers: text found at the
start of the first and of the last unit (in its heading or its first lines). The report
segments every book as step 1 does and compares. It is a measurement, not a test: hard
cases are expected to fail until the segmentation is improved.

With the arbiter, doubtful books are sent to the LLM arbiter as step 1 would (paid);
its answers are cached in runs/_seg-report/, and its costs logged there.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trame.config import Config
from trame.costs import CostLog
from trame.gutenberg import extract_metadata, read_book_file, strip_boilerplate
from trame.llm import LLMClient
from trame.segment_arbiter import SegmentArbiter
from trame.steps.s1_segment import Segment, arbitrate, segment

DEFAULT_EXPECTED_PATH = Path("data/segmentation_expected.toml")
MARKER_SPAN = 400  # characters of the unit's text searched for a marker, after its heading
ARBITER_RUN_ID = "_seg-report"  # runs/_seg-report/: cached arbiter answers and their costs


class ExpectedBook(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chapters: int = Field(ge=1)
    first: str = Field(min_length=1)
    last: str = Field(min_length=1)
    group: Literal["control", "hard"]
    note: str = ""


def load_expected(path: Path) -> dict[str, ExpectedBook]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    return {book_id: ExpectedBook.model_validate(entry) for book_id, entry in data.items()}


@dataclass(frozen=True)
class BookResult:
    book_id: str
    expected: ExpectedBook
    found: int | None = None  # None when the book could not be read
    first_ok: bool = False
    last_ok: bool = False
    warnings: int = 0
    source: str = ""  # "headings", "contents" or "arbiter"
    doubts: tuple[str, ...] = ()
    arbiter: str | None = None  # "kept", "replaced" or "failed" when the arbiter was asked
    arbiter_failure: str | None = None
    error: str | None = None

    @property
    def count_ok(self) -> bool:
        return self.found == self.expected.chapters

    @property
    def passed(self) -> bool:
        return self.count_ok and self.first_ok and self.last_ok


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def has_marker(unit: Segment, marker: str) -> bool:
    """The marker is in the unit's heading or title, or in the first lines of its text."""
    haystack = " ".join([unit.heading.text, unit.heading.title, unit.text[:MARKER_SPAN]])
    return _normalize(marker) in _normalize(haystack)


def evaluate_book(
    config: Config, book_id: str, expected: ExpectedBook, arbiter: bool = False, llm: LLMClient | None = None
) -> BookResult:
    path = config.book_path(book_id)
    if not path.is_file():
        return BookResult(book_id, expected, error=f"missing: {path}")
    raw = read_book_file(path)
    body = strip_boilerplate(raw)
    min_words = config.segment.min_chapter_words
    result = segment(body, min_words)
    if arbiter and result.doubts:
        meta = extract_metadata(raw)
        run_dir = config.run_dir(ARBITER_RUN_ID)
        judge = SegmentArbiter(
            config, CostLog(run_dir), run_dir / f"{book_id}.json", meta.get("title", ""), meta.get("author", ""), llm
        )
        result = arbitrate(body, result, min_words, judge)
    units = result.chapters
    return BookResult(
        book_id,
        expected,
        found=len(units),
        first_ok=bool(units) and has_marker(units[0], expected.first),
        last_ok=bool(units) and has_marker(units[-1], expected.last),
        warnings=len(result.warnings),
        source=result.source,
        doubts=tuple(result.doubts),
        arbiter=result.arbiter,
        arbiter_failure=next((w for w in result.warnings if w.startswith("Segmentation arbiter")), None),
    )


def evaluate(
    config: Config, expected: dict[str, ExpectedBook], arbiter: bool = False, llm: LLMClient | None = None
) -> list[BookResult]:
    return [evaluate_book(config, book_id, exp, arbiter, llm) for book_id, exp in expected.items()]


def format_report(results: list[BookResult]) -> str:
    def mark(ok: bool) -> str:
        return "ok" if ok else "--"

    width = max([len("Book"), *(len(r.book_id) for r in results)])
    header = (
        f"{'Book':<{width}}  {'Group':<7}  {'Expected':>8}  {'Found':>5}  {'Diff':>5}  First  Last  Warnings  "
        f"Source    Doubts  Arbiter"
    )
    lines = [header, "-" * len(header)]
    for r in results:
        if r.error:
            lines.append(f"{r.book_id:<{width}}  {r.expected.group:<7}  {r.expected.chapters:>8}  {r.error}")
            continue
        diff = r.found - r.expected.chapters
        lines.append(
            f"{r.book_id:<{width}}  {r.expected.group:<7}  {r.expected.chapters:>8}  {r.found:>5}  {diff:>+5}  "
            f"{mark(r.first_ok):<5}  {mark(r.last_ok):<4}  {r.warnings:>8}  {r.source:<8}  {len(r.doubts):>6}  "
            f"{r.arbiter or '-'}"
        )
    lines.append("")
    for group in ("control", "hard"):
        rows = [r for r in results if r.expected.group == group]
        if rows:
            passed = sum(r.passed for r in rows)
            exact = sum(r.count_ok for r in rows)
            lines.append(f"{group}: {passed}/{len(rows)} books fully right ({exact}/{len(rows)} with the right count)")
    for group in ("control", "hard"):
        flagged = sum(bool(r.doubts) for r in results if r.expected.group == group and not r.error)
        total = sum(r.expected.group == group and not r.error for r in results)
        if total:
            lines.append(f"{group}: {flagged}/{total} books with doubts")
    doubtful = [r for r in results if r.doubts]
    if doubtful:
        lines.append("")
        lines.append("Doubts:")
        lines += [f"  {r.book_id}: {'; '.join(r.doubts)}" for r in doubtful]
    failures = [r for r in results if r.arbiter_failure]
    if failures:
        lines.append("")
        lines.append("Arbiter failures:")
        lines += [f"  {r.book_id}: {r.arbiter_failure}" for r in failures]
    missing = sum(r.error is not None for r in results)
    if missing:
        lines.append(f"{missing} book(s) could not be read")
    return "\n".join(lines)
