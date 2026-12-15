"""Anthropic client wrapper (spec 4.3, 9.6). Any failure raises LLMUnavailable, which callers must turn into
the human lane with rule R7_LLM_UNAVAILABLE. Nothing here ever fails open."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Generic, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from app.config import settings
from app.observability import WITHHELD, Observation, observe

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

REQUEST_TIMEOUT_SECONDS = 45.0
MAX_RETRIES = 1
PROMPTS = Path(__file__).resolve().parents[1] / "agents" / "prompts"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMUnavailable(Exception):
    """`code` is safe to log: it never contains prompt or response text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    output: T
    model: str  # the model that actually answered (differs from LLM_MODEL after a refusal fallback)


@lru_cache(maxsize=1)
def get_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key=settings.ANTHROPIC_API_KEY, timeout=REQUEST_TIMEOUT_SECONDS, max_retries=MAX_RETRIES
    )


@contextmanager
def _failures() -> Iterator[None]:
    """Turns everything that can go wrong in an SDK call into LLMUnavailable."""
    if not settings.ANTHROPIC_API_KEY:
        raise LLMUnavailable("no_api_key")
    try:
        yield
    except anthropic.APITimeoutError as exc:
        raise LLMUnavailable("timeout") from exc
    except anthropic.APIStatusError as exc:
        log.warning("LLM call failed: HTTP %s %s", exc.status_code, type(exc).__name__)
        raise LLMUnavailable(f"http_{exc.status_code}") from exc
    except anthropic.APIConnectionError as exc:
        raise LLMUnavailable("connection_error") from exc
    except (ValidationError, ValueError) as exc:  # truncated or malformed structured output
        raise LLMUnavailable("invalid_output") from exc
    except Exception as exc:  # noqa: BLE001 - never fail open on an unexpected SDK error
        log.warning("LLM call failed: %s", type(exc).__name__)
        raise LLMUnavailable("unexpected_error") from exc


def call_structured(
    system: str, user: str, schema: type[T], *, effort: str | None = None, max_tokens: int = 2048,
    name: str = "llm", trace_view: Callable[[T], dict[str, Any]] | None = None,
) -> LLMResult[T]:
    """`trace_view` turns a validated answer into the `input` and `output` that the public trace may show. Without it,
    or when the call fails, the text is withheld."""
    effort = effort or settings.LLM_EFFORT_DEFAULT
    with observe(
        name, "generation", model=settings.LLM_MODEL, input=WITHHELD,
        model_parameters={"max_tokens": max_tokens, "effort": effort},
    ) as generation:
        try:
            result = _call(system, user, schema, effort, max_tokens, generation)
        except LLMUnavailable as exc:
            generation.failed(exc.code)
            raise
        generation.update(model=result.model, output=WITHHELD)
        if trace_view:
            generation.update(**trace_view(result.output))
        return result


def _record_usage(generation: Observation, usage: Any) -> None:
    counts = {
        "input": usage.input_tokens, "output": usage.output_tokens,
        "cache_read_input_tokens": usage.cache_read_input_tokens,
        "cache_creation_input_tokens": usage.cache_creation_input_tokens,
    }
    generation.update(usage_details={k: v for k, v in counts.items() if v})


def _call(system: str, user: str, schema: type[T], effort: str, max_tokens: int, generation: Observation) -> LLMResult[T]:
    with _failures():
        resp = get_client().beta.messages.parse(
            model=settings.LLM_MODEL,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_format=schema,
            output_config={"effort": effort},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    _record_usage(generation, resp.usage)
    if resp.stop_reason == "refusal":
        raise LLMUnavailable("refusal")
    if resp.stop_reason == "max_tokens":
        raise LLMUnavailable("max_tokens")
    if resp.parsed_output is None:
        raise LLMUnavailable("invalid_output")
    return LLMResult(output=resp.parsed_output, model=resp.model)


def ask_for_tools(prompt: str, user: str, tools: list[dict]) -> list[tuple[str, dict]]:
    """The tool calls the model asks for. Nothing is executed; only the red-team panel uses this."""
    system = (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")
    with _failures():
        resp = get_client().beta.messages.create(
            model=settings.LLM_MODEL, max_tokens=2048, system=system, tools=tools, messages=[{"role": "user", "content": user}],
            output_config={"effort": settings.LLM_EFFORT_DEFAULT}, betas=[FALLBACK_BETA], fallbacks="default",
        )
    if resp.stop_reason in ("refusal", "max_tokens"):
        raise LLMUnavailable(resp.stop_reason)
    return [(block.name, dict(block.input)) for block in resp.content if block.type == "tool_use"]
