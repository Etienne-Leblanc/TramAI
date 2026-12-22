from types import SimpleNamespace

import httpx2
import pytest
from anthropic import APIConnectionError, transform_schema
from pydantic import BaseModel, field_validator

from trame.costs import CostLog
from trame.llm.anthropic import FALLBACK_BETA, AnthropicLLMClient
from trame.llm.base import LLMError


class Answer(BaseModel):
    word: str

    @field_validator("word")
    @classmethod
    def not_banned(cls, v: str) -> str:
        if v == "banned":
            raise ValueError("banned word")
        return v


def usage(inp=1000, out=200, cw=0, cr=0):
    return SimpleNamespace(
        input_tokens=inp, output_tokens=out, cache_creation_input_tokens=cw, cache_read_input_tokens=cr
    )


def response(text='{"word": "ok"}', stop="end_turn", model="claude-haiku-5-5", **kw):
    content = [SimpleNamespace(type="thinking", thinking="")]
    if text is not None:
        content.append(SimpleNamespace(type="text", text=text))
    return SimpleNamespace(
        content=content, stop_reason=stop, model=model, usage=usage(**kw),
        stop_details=SimpleNamespace(category="cyber") if stop == "refusal" else None,
    )


class FakeStream:
    """Like the SDK's message stream: events, then the final message."""

    def __init__(self, resp, cut):
        self.current_message_snapshot = resp
        self.cut = cut

    def __enter__(self):
        if self.cut == "before":
            raise connection_error()
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        yield SimpleNamespace(type="message_start")
        if self.cut == "during":
            raise connection_error()
        yield SimpleNamespace(type="message_stop")

    def get_final_message(self):
        return self.current_message_snapshot


def connection_error():
    return APIConnectionError(message="disconnected", request=httpx2.Request("POST", "https://example.test"))


class FakeAnthropic:
    def __init__(self, resp, cut=None):
        self.calls = []
        self.resp = resp
        self.cut = cut
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    def stream(self, **kwargs):
        self.calls.append(kwargs)
        return FakeStream(self.resp, self.cut)


def make(config, tmp_path, resp, cut=None):
    fake = FakeAnthropic(resp, cut)
    costs = CostLog(tmp_path / "run")
    return AnthropicLLMClient(config.llm, fake, costs), fake, costs


def test_haiku_request_and_cost(config, tmp_path):
    client, fake, costs = make(config, tmp_path, response(inp=10_000, out=2_000))
    out = client.complete(step="summaries", system="sys", user="hello", output_type=Answer)

    assert out == Answer(word="ok")
    [req] = fake.calls
    assert req == {
        "model": "claude-haiku-5-5",
        "max_tokens": 16000,
        "system": "sys",
        "messages": [{"role": "user", "content": "hello"}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": transform_schema(Answer)}},
    }
    [entry] = costs.entries()
    assert (entry.step, entry.model, entry.input_tokens, entry.output_tokens) == ("summaries", "claude-haiku-5-5", 10_000, 2_000)
    assert entry.cost_usd == pytest.approx((10_000 * 0.10 + 2_000 * 0.50) / 1e6)


def test_sonnet_uses_fallback(config, tmp_path):
    client, fake, _ = make(config, tmp_path, response(model="claude-sonnet-5-5"))
    client.complete(step="chapter_analysis", system="s", user="u", output_type=Answer)
    req = fake.calls[0]
    assert req["model"] == "claude-sonnet-5-5"
    assert req["output_config"]["effort"] == "high"
    assert req["betas"] == [FALLBACK_BETA]
    assert req["fallbacks"] == "default"


def test_fallback_model_without_price_uses_requested_price(config, tmp_path):
    client, _, costs = make(config, tmp_path, response(model="claude-sonnet-5", inp=1_000_000, out=0))
    client.complete(step="chapter_analysis", system="s", user="u", output_type=Answer)
    [entry] = costs.entries()
    assert entry.model == "claude-sonnet-5"
    assert entry.cost_usd == pytest.approx(2.0)


def test_cache_tokens_are_priced(config, tmp_path):
    client, _, costs = make(config, tmp_path, response(model="claude-sonnet-5-5", inp=0, out=0, cw=1_000_000, cr=1_000_000))
    client.complete(step="chapter_analysis", system="s", user="u", output_type=Answer)
    assert costs.total() == pytest.approx(2.0 * 1.25 + 2.0 * 0.1)


@pytest.mark.parametrize(
    ("resp", "match"),
    [
        (response(text=None, stop="refusal"), "refused"),
        (response(text='{"wo', stop="max_tokens"), "truncated"),
        (response(text=None, stop="end_turn"), "no structured output"),
        (response(text='{"word": "banned"}'), "does not match Answer"),
        (response(text="not json"), "does not match Answer"),
    ],
)
def test_failures_raise_but_are_logged(config, tmp_path, resp, match):
    client, _, costs = make(config, tmp_path, resp)
    with pytest.raises(LLMError, match=match):
        client.complete(step="summaries", system="s", user="u", output_type=Answer)
    assert len(costs.entries()) == 1


@pytest.mark.parametrize(("cut", "match", "logged"), [("before", "no answer", 0), ("during", "cut off", 1)])
def test_a_lost_connection_is_reported_and_a_started_answer_is_logged(config, tmp_path, cut, match, logged):
    client, _, costs = make(config, tmp_path, response(inp=9_000, out=5), cut)
    with pytest.raises(LLMError, match=match):
        client.complete(step="summaries", system="s", user="u", output_type=Answer)
    assert [e.input_tokens for e in costs.entries()] == [9_000] * logged


def test_a_step_may_have_its_own_token_limit(config, tmp_path):
    llm = config.llm.model_copy(update={"max_tokens_by_step": {"book_analysis": 20000}})
    client, fake, _ = make(config.model_copy(update={"llm": llm}), tmp_path, response(model="claude-sonnet-5-5"))
    client.complete(step="book_analysis", system="s", user="u", output_type=Answer)
    assert fake.calls[0]["max_tokens"] == 20000 != config.llm.max_tokens


def test_unknown_step(config, tmp_path):
    from trame.config import ConfigError

    client, fake, _ = make(config, tmp_path, response())
    with pytest.raises(ConfigError):
        client.complete(step="nope", system="s", user="u", output_type=Answer)
    assert fake.calls == []
