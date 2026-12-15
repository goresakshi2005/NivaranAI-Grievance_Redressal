"""Anthropic client wrapper (spec 4.3, 9.6). Any failure raises LLMUnavailable, which callers must turn into
the human lane with rule R7_LLM_UNAVAILABLE. Nothing here ever fails open."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Generic, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from app.config import settings

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

REQUEST_TIMEOUT_SECONDS = 45.0
MAX_RETRIES = 1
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


def call_structured(
    system: str, user: str, schema: type[T], *, effort: str | None = None, max_tokens: int = 2048
) -> LLMResult[T]:
    if not settings.ANTHROPIC_API_KEY:
        raise LLMUnavailable("no_api_key")
    try:
        resp = get_client().beta.messages.parse(
            model=settings.LLM_MODEL,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_format=schema,
            output_config={"effort": effort or settings.LLM_EFFORT_DEFAULT},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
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

    if resp.stop_reason == "refusal":
        raise LLMUnavailable("refusal")
    if resp.stop_reason == "max_tokens":
        raise LLMUnavailable("max_tokens")
    if resp.parsed_output is None:
        raise LLMUnavailable("invalid_output")
    return LLMResult(output=resp.parsed_output, model=resp.model)
