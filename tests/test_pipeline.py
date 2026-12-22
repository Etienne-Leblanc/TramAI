from pathlib import Path

import pytest

from trame.pipeline import (
    PipelineError,
    RunContext,
    Step,
    StepStatus,
    parse_chapters,
    parse_steps,
    run_pipeline,
    run_step,
    select_steps,
    write_text_atomic,
)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("3", [3]),
        ("1-5", [1, 2, 3, 4, 5]),
        ("1-3,7,9-10", [1, 2, 3, 7, 9, 10]),
        (" 2 , 1-2 ", [1, 2]),
    ],
)
def test_parse_chapters(spec, expected):
    assert parse_chapters(spec) == expected


@pytest.mark.parametrize("spec", ["", "a", "5-3", "0-2", "1,,2", "1-", "-3"])
def test_parse_chapters_invalid(spec):
    with pytest.raises(PipelineError):
        parse_chapters(spec)


def test_parse_steps():
    assert parse_steps("segment, summaries") == ["segment", "summaries"]
    with pytest.raises(PipelineError):
        parse_steps(" , ")


class CountingStep:
    """A fake step writing one file per chapter, counting how often it runs."""

    def __init__(self, name: str, chapters: list[int]):
        self.chapters = chapters
        self.calls = 0
        self.written: list[Path] = []
        self.step = Step(name=name, outputs=self.outputs, run=self.run)

    def path(self, ctx: RunContext, n: int) -> Path:
        return ctx.run_dir / self.step.name / f"{n:02d}.txt"

    def outputs(self, ctx: RunContext) -> list[Path]:
        return [self.path(ctx, n) for n in self.chapters if ctx.wants_chapter(n)]

    def run(self, ctx: RunContext) -> None:
        self.calls += 1
        for p in self.outputs(ctx):
            if ctx.needs(p):
                write_text_atomic(p, "done")
                self.written.append(p)


def test_step_runs_then_is_cached(config):
    fake = CountingStep("fake", [1, 2, 3])
    ctx = RunContext(book_id="book", config=config)

    assert run_step(fake.step, ctx) is StepStatus.RAN
    assert len(fake.written) == 3
    assert run_step(fake.step, ctx) is StepStatus.SKIPPED
    assert fake.calls == 1


def test_force_recomputes(config):
    fake = CountingStep("fake", [1, 2])
    run_step(fake.step, RunContext(book_id="book", config=config))
    assert run_step(fake.step, RunContext(book_id="book", config=config, force=True)) is StepStatus.RAN
    assert len(fake.written) == 4


def test_partial_outputs_only_fill_the_gaps(config):
    fake = CountingStep("fake", [1, 2, 3])
    ctx = RunContext(book_id="book", config=config)
    run_step(fake.step, ctx)
    fake.path(ctx, 2).unlink()
    fake.written.clear()

    assert run_step(fake.step, ctx) is StepStatus.RAN
    assert fake.written == [fake.path(ctx, 2)]


def test_chapter_subset(config):
    fake = CountingStep("fake", [1, 2, 3, 4])
    ctx = RunContext(book_id="book", config=config, chapters=[2, 3])
    run_step(fake.step, ctx)
    assert sorted(p.name for p in fake.written) == ["02.txt", "03.txt"]


def test_select_and_run_pipeline_in_order(config):
    a, b, c = CountingStep("a", [1]), CountingStep("b", [1]), CountingStep("c", [1])
    registry = [a.step, b.step, c.step]

    assert [s.name for s in select_steps(["c", "a"], registry)] == ["a", "c"]
    with pytest.raises(PipelineError, match="zzz"):
        select_steps(["zzz"], registry)

    ctx = RunContext(book_id="book", config=config)
    assert run_pipeline(ctx, ["c", "a"], registry) == {"a": StepStatus.RAN, "c": StepStatus.RAN}
    assert b.calls == 0
    assert run_pipeline(ctx, None, registry) == {
        "a": StepStatus.SKIPPED,
        "b": StepStatus.RAN,
        "c": StepStatus.SKIPPED,
    }


def test_write_atomic_leaves_no_temp_file(tmp_path):
    target = tmp_path / "sub" / "out.json"
    write_text_atomic(target, '{"ok": true}')
    assert target.read_text(encoding="utf-8") == '{"ok": true}'
    assert [p.name for p in target.parent.iterdir()] == ["out.json"]
