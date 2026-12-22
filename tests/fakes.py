"""Test doubles shared by the step tests. No paid API is ever called."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from trame.llm.base import LLMClient


class FakeLLM(LLMClient):
    """Returns canned outputs built by `respond(step, user, output_type)`."""

    def __init__(self, respond: Callable[[str, str, type[BaseModel]], BaseModel]):
        self.respond = respond
        self.calls: list[tuple[str, str, str]] = []

    def complete(self, *, step, system, user, output_type):
        self.calls.append((step, system, user))
        return self.respond(step, user, output_type)
