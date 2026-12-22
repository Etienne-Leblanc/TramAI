"""Step 1: cut a Project Gutenberg TXT into one file per chapter.

Boilerplate removal is in trame.gutenberg, heading recognition in
trame.headings, the table of contents and the skeleton of possible headings
in trame.skeleton. The cut itself is free and deterministic; only when it is
doubtful, and if [segment] arbiter is on, the LLM arbiter of
trame.segment_arbiter reads the skeleton and keeps or corrects it (paid,
under 0.01 USD a book).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from trame.gutenberg import clean_chapter_text, extract_metadata, read_book_file, strip_boilerplate
from trame.headings import Heading, find_candidates, select_headings, sequence_warnings
from trame.llm import LLMClient
from trame.pipeline import PipelineError, RunContext, Step, write_text_atomic
from trame.schemas import Chapter, ChapterIndex
from trame.segment_arbiter import CACHE_FILE as ARBITER_CACHE_FILE
from trame.segment_arbiter import SegmentArbiter
from trame.skeleton import align_contents, find_contents, find_skeleton

NAME = "segment"
CHAPTERS_DIR = "chapters"
INDEX_FILE = "chapters.json"

# Back matter that may follow the last chapter, upper case on a line of its own.
_END_MATTER = re.compile(
    r"^\s*(THE END|FINIS|FOOTNOTES?|ENDNOTES|NOTES|APPENDIX|GLOSSARY|INDEX|TRANSCRIBER'?S NOTES?)\.?\s*$"
)


@dataclass
class Segment:
    heading: Heading
    part: str | None
    text: str

    @property
    def word_count(self) -> int:
        return len(self.text.split())


@dataclass
class Segmentation:
    chapters: list[Segment]
    warnings: list[str] = field(default_factory=list)
    source: str = "headings"  # "headings", "contents" (table of contents) or "arbiter"
    # Why the code's result may be wrong: the cue for the LLM arbiter.
    doubts: list[str] = field(default_factory=list)
    arbiter: str | None = None  # "kept", "replaced" or "failed" when the arbiter was asked


# A chapter holding more than this share of the book is suspect.
_OVERSIZED_SHARE = 0.5


def _cut_end_matter(lines: list[str]) -> list[str]:
    for i, line in enumerate(lines):
        if _END_MATTER.match(line) and (i == 0 or not lines[i - 1].strip()):
            return lines[:i]
    return lines


def _cut(lines: list[str], headings: list[Heading], min_words: int) -> tuple[list[Segment], list[Heading]]:
    """Chapters between the headings, and the headings kept (leading contents entries dropped)."""
    segments: list[Segment] = []
    part: str | None = None
    for k, h in enumerate(headings):
        if h.kind == "part":
            part = h.text
            continue
        end = headings[k + 1].line if k + 1 < len(headings) else len(lines)
        body = lines[h.end_line + 1 : end]
        if k + 1 == len(headings):
            body = _cut_end_matter(body)
        segments.append(Segment(h, part, clean_chapter_text("\n".join(body))))

    first_real = next((i for i, s in enumerate(segments) if s.word_count >= min_words), len(segments))
    chapters = segments[first_real:]
    kept_lines = {s.heading.line for s in chapters}
    first_line = chapters[0].heading.line if chapters else 0
    kept = [h for h in headings if h.line in kept_lines or (h.kind == "part" and h.line > first_line)]
    return chapters, kept


def _contents_headings(lines: list[str], candidates: list[Heading], parts: list[Heading]) -> list[Heading] | None:
    """Headings at the entries of the table of contents, if every entry is found in the text."""
    contents = find_contents(lines)
    if contents is None:
        return None
    matched = align_contents(contents, find_skeleton(lines, candidates))
    if matched is None or len(matched) < 2:
        return None
    headings = [
        Heading(s.line, s.end_line, s.text, "chapter", "contents", None, s.heading.title if s.heading else s.text)
        for s in matched
    ]
    first = headings[0].line
    return sorted(headings + [p for p in parts if p.line > first], key=lambda h: h.line)


def segment(text: str, min_words: int) -> Segmentation:
    """Split a book body into chapters.

    Text before the first chapter (title page, preface, contents) is dropped.
    Leading headings followed by fewer than `min_words` words are table of
    contents entries and are dropped too. After the first real chapter, a
    short chapter is kept and reported in the warnings.

    The numbered headings are used unless they are doubtful (fewer than two
    chapters, gaps in the numbering) and every entry of the table of contents
    is found in the text, in order: the entries then start the chapters.
    """
    lines = text.splitlines()
    candidates = find_candidates(lines)
    headings = select_headings(candidates)
    chapters, kept = _cut(lines, headings, min_words)
    numbering = sequence_warnings(kept)
    source = "headings"
    if len(chapters) < 2 or numbering:
        parts = [h for h in headings if h.kind == "part"]
        if (from_contents := _contents_headings(lines, candidates, parts)) is not None:
            chapters, kept = _cut(lines, from_contents, min_words)
            numbering, source = sequence_warnings(kept), "contents"

    warnings = numbering + _short_chapters(chapters, min_words)
    return Segmentation(chapters, warnings, source, _doubts(lines, chapters, numbering, source))


def _short_chapters(chapters: list[Segment], min_words: int) -> list[str]:
    return [f"Short chapter ({s.word_count} words): {s.heading.text!r}" for s in chapters if s.word_count < min_words]


def arbitrate(text: str, result: Segmentation, min_words: int, arbiter: SegmentArbiter) -> Segmentation:
    """Ask the arbiter about a doubtful segmentation of `text`.

    The arbiter is optional: if it fails (no key, network, wrong answer twice), the
    code's chapters are kept with a warning.
    """
    if not result.doubts:
        return result
    lines = text.splitlines()
    skeleton = find_skeleton(lines, find_candidates(lines))
    proposed = {s.heading.line for s in result.chapters}
    try:
        units = arbiter.choose(skeleton, proposed, result.doubts, find_contents(lines), len(text.split()))
    except Exception as e:  # noqa: BLE001 (any failure keeps the code's chapters)
        return replace(result, warnings=[*result.warnings, f"Segmentation arbiter failed: {e}"], arbiter="failed")
    if units is None:
        return replace(result, arbiter="kept")
    headings = [
        Heading(s.line, s.end_line, s.text, "chapter", "arbiter", None, s.heading.title if s.heading else s.text)
        for s in units
    ]
    chapters, _ = _cut(lines, headings, min_words)
    if len(chapters) < 2:
        return replace(result, warnings=[*result.warnings, "Segmentation arbiter: answer left out"], arbiter="failed")
    return Segmentation(chapters, _short_chapters(chapters, min_words), "arbiter", result.doubts, "replaced")


def _doubts(lines: list[str], chapters: list[Segment], numbering: list[str], source: str) -> list[str]:
    doubts: list[str] = []
    if len(chapters) < 2:
        doubts.append(f"{len(chapters)} chapter(s) found")
    if numbering:
        doubts.append(f"{len(numbering)} gap(s) in the chapter numbering")
    if source == "headings" and (contents := find_contents(lines)) and len(contents.entries) != len(chapters):
        doubts.append(f"The table of contents has {len(contents.entries)} entries for {len(chapters)} chapters")
    total = sum(s.word_count for s in chapters)
    if len(chapters) >= 2 and (big := max(chapters, key=lambda s: s.word_count)).word_count > _OVERSIZED_SHARE * total:
        doubts.append(f"One chapter holds most of the book: {big.heading.text!r}")
    return doubts


def chapters_dir(ctx: RunContext) -> Path:
    return ctx.run_dir / CHAPTERS_DIR


def index_path(ctx: RunContext) -> Path:
    return ctx.run_dir / INDEX_FILE


def load_index(ctx: RunContext) -> ChapterIndex:
    path = index_path(ctx)
    if not path.is_file():
        raise PipelineError(f"No chapter index at {path}: run the '{NAME}' step first")
    return ChapterIndex.model_validate_json(path.read_text(encoding="utf-8"))


def run(ctx: RunContext, llm: LLMClient | None = None) -> None:
    source = ctx.config.book_path(ctx.book_id)
    if not source.is_file():
        raise PipelineError(f"Book not found: {source}")
    raw = read_book_file(source)
    metadata = extract_metadata(raw)
    body = strip_boilerplate(raw)
    min_words = ctx.config.segment.min_chapter_words
    result = segment(body, min_words)
    if result.doubts and ctx.config.segment.arbiter:
        arbiter = SegmentArbiter(
            ctx.config,
            ctx.costs,
            ctx.run_dir / ARBITER_CACHE_FILE,
            metadata.get("title", ""),
            metadata.get("author", ""),
            llm=llm,
        )
        result = arbitrate(body, result, min_words, arbiter)
    if not result.chapters:
        raise PipelineError(f"No chapter heading found in {source}")

    out_dir = chapters_dir(ctx)
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("chapter_*.txt"):
        stale.unlink()

    chapters = []
    for number, seg in enumerate(result.chapters, start=1):
        rel = f"{CHAPTERS_DIR}/chapter_{number:02d}.txt"
        write_text_atomic(ctx.run_dir / rel, seg.text + "\n")
        chapters.append(
            Chapter(
                number=number,
                heading=seg.heading.text,
                title=seg.heading.title,
                part=seg.part,
                word_count=seg.word_count,
                file=rel,
            )
        )
    index = ChapterIndex(
        book_id=ctx.book_id,
        source=source.as_posix(),
        title=metadata.get("title"),
        author=metadata.get("author"),
        chapters=chapters,
        warnings=result.warnings,
        segmentation=result.source,
        doubts=result.doubts,
        arbiter=result.arbiter,
    )
    # The index is written last: its presence means the step completed.
    write_text_atomic(index_path(ctx), index.model_dump_json(indent=2))


STEP = Step(name=NAME, outputs=lambda ctx: [index_path(ctx)], run=run)
