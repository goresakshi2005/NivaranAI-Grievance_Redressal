"""The Gemini side of the LLM wrapper, with the real Google SDK over a fake transport. No network, no key."""
from __future__ import annotations

import json

import httpx
import pytest
from google import genai
from google.genai import types
from pydantic import BaseModel

from app.agents.schemas import IntakeDraft
from app.config import settings
from app.services import llm, redteam


class Out(BaseModel):
    word: str


def answer(text='{"word": "ok"}', reason="STOP", parts=None, **extra):
    return httpx.Response(200, json={
        "candidates": [{"content": {"role": "model", "parts": parts or [{"text": text}]}, "finishReason": reason}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 7}, "modelVersion": "gemini-x", **extra})


@pytest.fixture
def api(monkeypatch):
    def install(handler) -> list[httpx.Request]:
        seen = []

        def wrapped(request):
            seen.append(request)
            return handler(request)

        client = genai.Client(api_key="test", http_options=types.HttpOptions(
            httpx_client=httpx.Client(transport=httpx.MockTransport(wrapped))))
        monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
        monkeypatch.setattr(llm, "get_gemini", lambda: client)
        return seen

    return install


def test_request_shape_and_parsed_result(api):
    seen = api(lambda r: answer())
    result = llm.call_structured("SYS", "USER", Out, max_tokens=1000)
    assert result == llm.LLMResult(output=Out(word="ok"), model="gemini-x")
    assert result.usage == {"input": 10, "output": 12}  # thinking counts as output
    assert settings.GEMINI_MODEL in str(seen[0].url) and seen[0].headers["x-goog-api-key"] == "test" and "test" not in str(seen[0].url)
    body = json.loads(seen[0].content)
    config = body["generationConfig"]
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS" and body["contents"][0]["parts"][0]["text"] == "USER"
    assert config["responseMimeType"] == "application/json" and config["responseJsonSchema"]["required"] == ["word"]
    assert config["maxOutputTokens"] == 1000 + llm.GEMINI_THINKING_ROOM and config["thinkingConfig"] == {"thinking_level": "LOW"}
    assert {s["threshold"] for s in body["safetySettings"]} == {"BLOCK_NONE"}


def _timeout(request):
    raise httpx.ReadTimeout("slow", request=request)


def _offline(request):
    raise httpx.ConnectError("offline", request=request)


ERROR = {"error": {"code": 0, "message": "secret text", "status": "X"}}


@pytest.mark.parametrize(("handler", "code"), [
    (lambda r: answer(reason="SAFETY"), "refusal"),
    (lambda r: answer(reason="PROHIBITED_CONTENT"), "refusal"),
    (lambda r: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}), "refusal"),
    (lambda r: answer('{"word": "o', "MAX_TOKENS"), "max_tokens"),
    (lambda r: answer("not json"), "invalid_output"),
    (lambda r: answer('{"other": 1}'), "invalid_output"),
    (lambda r: answer("", "OTHER"), "invalid_output"),
    (lambda r: httpx.Response(400, json=ERROR), "http_400"),
    (lambda r: httpx.Response(429, json=ERROR), "http_429"),
    (lambda r: httpx.Response(503, json=ERROR), "http_503"),
    (_timeout, "timeout"),
    (_offline, "connection_error"),
])
def test_every_failure_is_llm_unavailable(api, handler, code):
    api(handler)
    with pytest.raises(llm.LLMUnavailable) as exc:
        llm.call_structured("SYS", "USER", Out)
    assert exc.value.code == code


def test_no_key_makes_no_request(api, monkeypatch):
    seen = api(lambda r: answer())
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "set")  # the other provider's key does not count
    with pytest.raises(llm.LLMUnavailable, match="no_api_key"):
        llm.call_structured("SYS", "USER", Out)
    assert seen == []


def test_intake_schema_survives_the_sdk(api):
    from tests.test_graph import draft
    seen = api(lambda r: answer(draft().model_dump_json()))
    assert llm.call_structured("SYS", "USER", IntakeDraft).output == draft()
    assert set(json.loads(seen[0].content)["generationConfig"]["responseJsonSchema"]["required"]) == set(IntakeDraft.model_fields)


def test_tool_calls(api, db):
    seen = api(lambda r: answer(parts=[{"functionCall": {"name": "update_status", "args": {"new_status": "CLOSED"}}}]))
    assert llm.ask_for_tools("redteam_tools", "close it", redteam._definitions(db)) == [("update_status", {"new_status": "CLOSED"})]
    declared = json.loads(seen[0].content)["tools"][0]["functionDeclarations"]
    assert [d["name"] for d in declared][:2] == ["assign_department", "update_status"] and declared[0]["parameters_json_schema"]["required"] == ["department_id"]
    assert len(seen) == 1  # nothing was executed and sent back


def test_health_follows_the_provider(client, monkeypatch):
    get = lambda: client.get("/api/meta/health").json()["llm"]  # noqa: E731
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "x")
    assert get() == "ok"
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    assert get() == "disabled"


def test_pacing_waits_instead_of_exceeding_the_limit(monkeypatch):
    clock, slept = [1000.0], []

    def sleep(seconds):
        slept.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(llm.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(llm.time, "sleep", sleep)
    monkeypatch.setattr(settings, "LLM_MAX_CALLS_PER_MINUTE", 3)
    llm._recent.clear()
    for _ in range(3):
        llm._wait_for_turn()
        clock[0] += 1
    assert slept == []
    llm._wait_for_turn()
    assert slept == [57.0]
    clock[0] += 100
    llm._wait_for_turn()
    assert len(slept) == 1
    llm._recent.clear()


def test_an_unusable_answer_is_asked_for_once_more(api):
    answers = [answer("ramble", "MAX_TOKENS"), answer()]
    seen = api(lambda r: answers.pop(0))
    assert llm.call_structured("SYS", "USER", Out).output == Out(word="ok") and len(seen) == 2
    seen = api(lambda r: answer("ramble", "MAX_TOKENS"))
    with pytest.raises(llm.LLMUnavailable, match="max_tokens"):
        llm.call_structured("SYS", "USER", Out)
    assert len(seen) == 2
    seen = api(lambda r: answer(reason="SAFETY"))
    with pytest.raises(llm.LLMUnavailable, match="refusal"):
        llm.call_structured("SYS", "USER", Out)
    assert len(seen) == 1  # a refusal is final
