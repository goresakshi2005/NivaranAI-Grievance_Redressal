"""Langfuse tracing (spec 13). Traces are PUBLIC, so nothing is captured automatically: callers pass exactly what
may be shown. Tracing must never affect a ticket: every SDK call is guarded, and without keys this is a no-op.

One trace covers the intake chat and the graph run. Its id is derived from the intake session, which is known
before the ticket exists."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from langfuse import Langfuse, is_langfuse_span, propagate_attributes
from opentelemetry.sdk.trace import TracerProvider

from app.config import settings
from app.services.identity import mask_pii

log = logging.getLogger(__name__)

TRACE_NAME = "ticket-run"
WITHHELD = "[withheld: this trace is public]"
TIMEOUT_SECONDS = 5

_client: Langfuse | None = None
_reachable = False
_trace_id: ContextVar[str | None] = ContextVar("nivaran_trace_id", default=None)


def init() -> None:
    """Called once at startup. Also checks the keys, which fills the project id used in trace links."""
    global _client, _reachable
    if not (settings.LANGFUSE_PUBLIC_KEY and settings.LANGFUSE_SECRET_KEY):
        log.info("Langfuse is disabled: no keys")
        return
    try:
        _client = Langfuse(
            public_key=settings.LANGFUSE_PUBLIC_KEY, secret_key=settings.LANGFUSE_SECRET_KEY,
            base_url=settings.LANGFUSE_BASE_URL, timeout=TIMEOUT_SECONDS,
            # Our own provider and filter: spans of other libraries (the Anthropic SDK emits some) never get out.
            tracer_provider=TracerProvider(), should_export_span=is_langfuse_span,
        )
        _reachable = _client.get_trace_url(trace_id="0" * 32) is not None
    except Exception as exc:  # noqa: BLE001
        log.warning("Langfuse is not reachable: %s", type(exc).__name__)


def shutdown() -> None:
    _guard(lambda: _client and _client.shutdown())


def health() -> str:
    if _client is None:
        return "disabled" if not settings.LANGFUSE_PUBLIC_KEY else "error"
    return "ok" if _reachable else "error"


def _guard(call: Callable[[], Any]) -> Any:
    try:
        return call()
    except Exception as exc:  # noqa: BLE001
        log.warning("tracing call failed: %s", type(exc).__name__)
        return None


def _clean(value: Any) -> Any:
    """A last mask over everything that leaves for Langfuse."""
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_clean(v) for v in value]
    return value


class Observation:
    """A span that cannot raise. With tracing off it does nothing."""

    def __init__(self, span: Any = None) -> None:
        self._span = span
        self._failed = False

    def update(self, **fields: Any) -> None:
        if self._span is not None:
            _guard(lambda: self._span.update(**{k: _clean(v) if k in ("input", "output", "metadata") else v for k, v in fields.items()}))

    def update_from(self, **fields: Callable[[], Any]) -> None:
        """Like `update`, but builds the values inside the guard and only when tracing is on."""
        if self._span is not None:
            _guard(lambda: self.update(**{k: make() for k, make in fields.items()}))

    def failed(self, code: str) -> None:
        """The first reason wins: it is closer to the cause."""
        if self._failed:
            return
        self._failed = True
        self.update(level="ERROR", status_message=code)


@contextmanager
def _open(make: Callable[[], Any]) -> Iterator[Observation]:
    manager = _guard(make)
    span = _guard(manager.__enter__) if manager is not None else None
    observation = Observation(span)
    try:
        yield observation
    except BaseException as exc:
        # Only the type: OpenTelemetry would otherwise record the message, which may quote the complaint.
        observation.failed(type(exc).__name__)
        raise
    finally:
        if span is not None:
            _guard(lambda: manager.__exit__(None, None, None))


@contextmanager
def observe(name: str, as_type: str = "span", **fields: Any) -> Iterator[Observation]:
    """A step inside the current trace. Outside a trace (officer actions, callbacks) it records nothing."""
    if _client is None or _trace_id.get() is None:
        yield Observation()
        return
    with _open(lambda: _client.start_as_current_observation(name=name, as_type=as_type, **_clean(fields))) as observation:
        yield observation


def trace_id_for(seed: str) -> str | None:
    return Langfuse.create_trace_id(seed=seed) if _client else None


def current_trace_id() -> str | None:
    return _trace_id.get()


@contextmanager
def trace(
    seed: str, name: str, *, session_id: str | None = None, input: Any = None, trace_name: str = TRACE_NAME,
    trace_id: str | None = None,
) -> Iterator[Observation]:
    """Opens (or continues) the trace that belongs to `seed`, or the given one."""
    trace_id = (trace_id or trace_id_for(seed)) if _client else None
    if trace_id is None:
        yield Observation()
        return
    token = _trace_id.set(trace_id)
    try:
        with _open(lambda: propagate_attributes(trace_name=trace_name, session_id=session_id)):
            with _open(lambda: _client.start_as_current_observation(
                trace_context={"trace_id": trace_id}, name=name, as_type="agent", input=_clean(input)
            )) as observation:
                yield observation
    finally:
        _trace_id.reset(token)


def label_trace(tags: list[str], metadata: dict[str, Any]) -> None:
    """Trace-level labels known only at the end. Must run inside `trace`; also makes the trace public."""
    if _client is None:
        return
    values = {k: str(v) for k, v in metadata.items() if v is not None}
    with _open(lambda: propagate_attributes(tags=tags, metadata=values)):
        pass
    if settings.LANGFUSE_TRACES_PUBLIC:
        _guard(lambda: _client.set_current_trace_as_public())


def trace_url(trace_id: str | None) -> str | None:
    global _reachable
    if _client is None or trace_id is None:
        return None
    url = _guard(lambda: _client.get_trace_url(trace_id=trace_id))
    _reachable = url is not None
    return url


def flush() -> None:
    if _client is not None:
        _guard(lambda: _client.flush())
