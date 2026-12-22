"""LLM access: the LLMClient interface and its factory."""

from __future__ import annotations

from trame.config import ANTHROPIC_KEY_NAME, Config, get_secret
from trame.costs import CostLog
from trame.llm.base import LLMClient, LLMError

__all__ = ["LLMClient", "LLMError", "make_llm_client"]


def make_llm_client(config: Config, costs: CostLog) -> LLMClient:
    """Build the Anthropic client with the project key passed explicitly.

    The key comes from TRAME_ANTHROPIC_API_KEY, never ANTHROPIC_API_KEY
    (which would make Claude Code bill the API instead of the subscription).
    """
    import anthropic

    from trame.llm.anthropic import AnthropicLLMClient

    client = anthropic.Anthropic(api_key=get_secret(ANTHROPIC_KEY_NAME))
    return AnthropicLLMClient(config.llm, client, costs)
