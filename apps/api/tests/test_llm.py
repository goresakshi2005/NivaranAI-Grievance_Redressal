"""The LLM wrapper against the real Anthropic SDK over a fake HTTP transport: checks the request we send and
that every failure becomes LLMUnavailable. No network, no key."""
from __future__ import annotations

import json

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from app.services import llm


class Out(BaseModel):
    word: str


def message(text: str = '{"word": "ok"}', stop_reason: str = "end_turn", model: str = "claude-opus-5-5") -> dict:
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": model, "stop_sequence": None,
        "stop_reason": stop_reason, "content": [{"type": "text", "text": text}] if text else [],
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


@pytest.fixture
def api(monkeypatch):
    def install(handler) -> list[httpx2.Request]:
        seen: list[httpx2.Request] = []

        def wrapped(request):
            seen.append(request)
            return handler(request)

        client = anthropic.Anthropic(
            api_key="test", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(wrapped))
        )
        monkeypatch.setattr(llm.settings, "ANTHROPIC_API_KEY", "test")
        monkeypatch.setattr(llm, "get_client", lambda: client)
        return seen

    return install


def test_request_shape_and_parsed_result(api):
    seen = api(lambda r: httpx2.Response(200, json=message(model="claude-fallback")))
    result = llm.call_structured("SYS", "USER", Out)
    assert result.output == Out(word="ok")
    assert result.model == "claude-fallback"  # the model that answered, not the one requested
    assert result.usage == {"input": 1, "output": 1}
    body = json.loads(seen[0].content)
    assert body["model"] == llm.settings.LLM_MODEL
    assert body["max_tokens"] == 2048
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert body["messages"] == [{"role": "user", "content": "USER"}]
    assert body["fallbacks"] == "default"
    assert "temperature" not in body
    assert llm.FALLBACK_BETA in seen[0].headers["anthropic-beta"]


def _timeout(request):
    raise httpx2.ReadTimeout("slow", request=request)


def _offline(request):
    raise httpx2.ConnectError("offline", request=request)


ERROR = {"type": "error", "error": {"type": "api_error", "message": "x"}}


@pytest.mark.parametrize(("handler", "code"), [
    (lambda r: httpx2.Response(200, json=message(text="", stop_reason="refusal")), "refusal"),
    (lambda r: httpx2.Response(200, json=message(text='{"word": "o', stop_reason="max_tokens")), None),
    (lambda r: httpx2.Response(200, json=message(text="not json")), "invalid_output"),
    (lambda r: httpx2.Response(401, json=ERROR), "http_401"),
    (lambda r: httpx2.Response(529, json=ERROR), "http_529"),
    (_timeout, "timeout"),
    (_offline, "connection_error"),
])
def test_every_failure_is_llm_unavailable(api, handler, code):
    api(handler)
    with pytest.raises(llm.LLMUnavailable) as exc:
        llm.call_structured("SYS", "USER", Out)
    assert code is None or exc.value.code == code


def test_no_key_fails_without_any_request(api, monkeypatch):
    seen = api(lambda r: httpx2.Response(200, json=message()))
    monkeypatch.setattr(llm.settings, "ANTHROPIC_API_KEY", "")
    with pytest.raises(llm.LLMUnavailable, match="no_api_key"):
        llm.call_structured("SYS", "USER", Out)
    assert seen == []


def test_intake_schema_is_accepted_by_the_sdk(api):
    from app.agents.schemas import IntakeDraft
    seen = api(lambda r: httpx2.Response(500, json=ERROR))
    with pytest.raises(llm.LLMUnavailable, match="http_500"):
        llm.call_structured("SYS", "USER", IntakeDraft)
    schema = json.loads(seen[0].content)["output_config"]["format"]["schema"]
    assert set(schema["required"]) == set(IntakeDraft.model_fields)
