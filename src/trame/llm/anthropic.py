"""Anthropic implementation of LLMClient, with structured outputs."""

from __future__ import annotations

from typing import Any, Protocol

from anthropic import APIConnectionError, transform_schema
from pydantic import ValidationError

from trame.config import LLMConfig
from trame.costs import CostLog
from trame.llm.base import LLMClient, LLMError, T

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLike(Protocol):
    @property
    def beta(self) -> Any: ...


class AnthropicLLMClient(LLMClient):
    def __init__(self, llm: LLMConfig, client: AnthropicLike, costs: CostLog) -> None:
        self.llm = llm
        self.client = client
        self.costs = costs

    def build_request(self, *, step: str, system: str, user: str, output_type: type[T]) -> dict[str, Any]:
        model = self.llm.model_for(step)
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": self.llm.max_tokens_for(step),
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {
                "effort": self.llm.effort_for(step),
                "format": {"type": "json_schema", "schema": transform_schema(output_type)},
            },
        }
        if fallback := self.llm.fallback_for(model):
            request["betas"] = [FALLBACK_BETA]
            request["fallbacks"] = fallback
        return request

    def complete(self, *, step: str, system: str, user: str, output_type: type[T]) -> T:
        request = self.build_request(step=step, system=system, user=user, output_type=output_type)
        response = self._send(step, request)
        self._log(step, request["model"], response)

        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None)
            raise LLMError(f"Step '{step}': the model refused (category: {category})")
        if response.stop_reason == "max_tokens":
            raise LLMError(f"Step '{step}': output truncated at max_tokens={request['max_tokens']}")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise LLMError(f"Step '{step}': no structured output (stop_reason: {response.stop_reason})")
        try:
            return output_type.model_validate_json(text)
        except ValidationError as e:
            raise LLMError(f"Step '{step}': output does not match {output_type.__name__}:\n{e}") from e

    def _send(self, step: str, request: dict[str, Any]) -> Any:
        """The whole answer, received as a stream.

        Without streaming, nothing travels until the answer is complete, and some
        networks close a connection that stays silent for a minute. The request may
        then be billed, and retried by the SDK, without the cost log knowing.
        The output type is not given to the SDK: it would validate the answer itself,
        and an error there would escape before the call is logged.
        """
        partial = None
        try:
            with self.client.beta.messages.stream(**request) as stream:
                for event in stream:
                    if event.type == "message_start":
                        partial = stream.current_message_snapshot
                return stream.get_final_message()
        except APIConnectionError as e:
            if partial is None:
                raise LLMError(f"Step '{step}': no answer from the API ({e}). Check the connection, try again.") from e
            self._log(step, request["model"], partial)
            raise LLMError(
                f"Step '{step}': the answer was cut off ({e}). Its cost is logged, except for part of the output."
            ) from e

    def _log(self, step: str, requested_model: str, response: Any) -> None:
        # The model that actually answered may differ after a refusal fallback.
        served = getattr(response, "model", None) or requested_model
        pricing_model = served if served in self.llm.pricing else requested_model
        usage = response.usage
        self.costs.record_llm(
            step=step,
            model=served,
            pricing=self.llm.pricing_for(pricing_model),
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
        )
