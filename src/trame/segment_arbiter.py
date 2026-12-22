"""LLM arbiter of the segmentation (step 1, only when the code is unsure).

Hybrid segmentation: the code finds the chapters (trame.steps.s1_segment) and
says when it doubts. Haiku then reads the skeleton of possible headings
(trame.skeleton), never the book, and keeps or replaces the division. The code
checks the answer (known ids, increasing order, coverage of the book). The
verdict is cached with the request it answers, so the same skeleton is never
sent twice.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from trame.config import Config
from trame.costs import CostLog
from trame.llm import LLMClient, make_llm_client
from trame.llm.base import complete_checked
from trame.pipeline import write_text_atomic
from trame.prompts import load_prompt, load_text
from trame.schemas import SegmentArbiterOutput
from trame.skeleton import Contents, SkeletonLine

NAME = "segment_arbiter"
FIX_TEMPLATE = "fix_output"
CACHE_FILE = "segment_arbiter.json"
# The first unit may not start after this share of the book (front matter is shorter).
_MIN_COVERAGE = 0.6
_MAX_HEADING_CHARS = 90
_MAX_PREVIEW_CHARS = 60


class ArbiterVerdict(BaseModel):
    """A cached answer of the arbiter."""

    key: str  # hash of the prompt it answers
    decision: Literal["keep", "replace"]
    unit_lines: list[int]  # first line of each unit in the book body, when replacing
    structure: str


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def skeleton_listing(skeleton: list[SkeletonLine], proposed_lines: set[int]) -> str:
    """One row per skeleton line: id | words that follow | * | heading | first words after it."""
    return "\n".join(
        f"{k} | {s.words_after} | {'*' if s.line in proposed_lines else ' '} | "
        f"{_clip(s.text, _MAX_HEADING_CHARS)} | {_clip(s.preview, _MAX_PREVIEW_CHARS)}"
        for k, s in enumerate(skeleton, start=1)
    )


def check_units(out: SegmentArbiterOutput, skeleton: list[SkeletonLine]) -> list[str]:
    """What is wrong with a "replace" answer; nothing to check when it keeps the division."""
    if out.decision == "keep":
        return []
    ids = out.unit_starts
    if len(ids) < 2:
        return ["Give the ids of at least two unit starts, or keep the proposed division."]
    problems: list[str] = []
    unknown = [i for i in ids if not 1 <= i <= len(skeleton)]
    if unknown:
        problems.append(f"Unknown skeleton ids: {unknown}. Ids go from 1 to {len(skeleton)}.")
    if any(b <= a for a, b in zip(ids, ids[1:])):
        problems.append("The ids of unit starts must be strictly increasing.")
    if not unknown:
        total = sum(s.words_after for s in skeleton)
        covered = sum(s.words_after for s in skeleton[ids[0] - 1 :])
        if total and covered < _MIN_COVERAGE * total:
            problems.append(
                f"The units cover only {covered * 100 // total}% of the book's words: the first unit starts too late."
            )
    return problems


class SegmentArbiter:
    """Asks the arbiter, or reads its cached verdict."""

    def __init__(
        self,
        config: Config,
        costs: CostLog,
        cache_path: Path,
        book_title: str,
        book_author: str,
        llm: LLMClient | None = None,
    ) -> None:
        self.config = config
        self.costs = costs
        self.cache_path = cache_path
        self.book_title = book_title
        self.book_author = book_author
        self.llm = llm

    def choose(
        self,
        skeleton: list[SkeletonLine],
        proposed_lines: set[int],
        doubts: list[str],
        contents: Contents | None,
        word_count: int,
    ) -> list[SkeletonLine] | None:
        """The skeleton lines that start each unit, or None to keep the proposed division.

        Raises LLMError when the answer is still wrong after one retry.
        """
        prompts_dir = self.config.paths.prompts_dir
        system, user = load_prompt(prompts_dir, NAME).render(
            book_title=self.book_title or "(unknown)",
            book_author=self.book_author or "(unknown)",
            word_count=word_count,
            proposed_count=len(proposed_lines),
            doubts="\n".join(f"- {d}" for d in doubts),
            contents="\n".join(contents.entries) if contents else "(none found)",
            skeleton=skeleton_listing(skeleton, proposed_lines),
        )
        key = hashlib.sha256(f"{system}\n{user}".encode()).hexdigest()
        verdict = self._cached(key)
        if verdict is None:
            out = complete_checked(
                self.llm or make_llm_client(self.config, self.costs),
                step=NAME,
                system=system,
                user=user,
                output_type=SegmentArbiterOutput,
                check=lambda o: check_units(o, skeleton),
                fix_template=load_text(prompts_dir, FIX_TEMPLATE),
            )
            lines = [skeleton[i - 1].line for i in out.unit_starts] if out.decision == "replace" else []
            verdict = ArbiterVerdict(key=key, decision=out.decision, unit_lines=lines, structure=out.structure)
            write_text_atomic(self.cache_path, verdict.model_dump_json(indent=2))
        if verdict.decision == "keep" or set(verdict.unit_lines) == proposed_lines:
            return None
        by_line = {s.line: s for s in skeleton}
        return [by_line[line] for line in verdict.unit_lines]

    def _cached(self, key: str) -> ArbiterVerdict | None:
        if not self.cache_path.is_file():
            return None
        verdict = ArbiterVerdict.model_validate_json(self.cache_path.read_text(encoding="utf-8"))
        return verdict if verdict.key == key else None
