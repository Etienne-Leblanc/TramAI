"""LLMClient interface. Step code only talks to this, never to a SDK."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from string import Template
from typing import TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model returned no usable structured output (refusal, truncation...)."""


class LLMClient(ABC):
    @abstractmethod
    def complete(self, *, step: str, system: str, user: str, output_type: type[T]) -> T:
        """One paid call. The model and effort come from the config for `step`.

        Returns an instance of `output_type`, validated by Pydantic.
        Every call is logged in the cost journal, even when it fails.
        """


def complete_checked(
    llm: LLMClient,
    *,
    step: str,
    system: str,
    user: str,
    output_type: type[T],
    check: Callable[[T], list[str]],
    fix_template: str,
    weaknesses: Callable[[T], list[str]] | None = None,
    repair: Callable[[T], T] | None = None,
) -> T:
    """complete(), then checks the code cannot express in the schema.

    If `check` finds problems, the model gets one more try with its previous
    answer and the list of problems (`fix_template`, variables $previous_user,
    $previous_answer, $problems). Raises LLMError if the second answer fails too.

    `weaknesses` finds what makes a usable answer poor. It also asks for the second
    try, but never throws away a paid answer: the best usable one is returned.
    `repair` corrects small slips in each answer before it is checked.
    """
    weak = weaknesses or (lambda output: [])
    repair = repair or (lambda output: output)
    output = repair(llm.complete(step=step, system=system, user=user, output_type=output_type))
    problems = check(output)
    remarks = weak(output)
    if not problems and not remarks:
        return output
    retry = Template(fix_template).substitute(
        previous_user=user,
        previous_answer=output.model_dump_json(indent=2),
        problems="\n".join(f"- {p}" for p in problems + remarks),
    )
    usable = None if problems else output
    try:
        second = repair(llm.complete(step=step, system=system, user=retry, output_type=output_type))
        problems = check(second)
        if problems:
            raise LLMError(f"Step '{step}': output still rejected after one retry:\n" + "\n".join(problems))
    except LLMError:
        if usable is None:
            raise
        return usable
    return usable if usable is not None and len(weak(second)) > len(remarks) else second
