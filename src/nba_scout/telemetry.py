"""Optional OpenTelemetry tracing.

Nothing here is required: if the `otel` extra is not installed, or tracing is not
enabled, `traced` is a pass-through and the app behaves exactly as before.

Enable by setting either
    OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318   # any OTLP/HTTP collector
or
    NBA_SCOUT_OTEL_CONSOLE=true                         # print spans to stdout

Each graph node becomes a span (`node.router`, `node.rules`, ...) with attributes
for the routing decision, retrieval size and answer length, nested under the
FastAPI request span.
"""

from __future__ import annotations

import functools
import logging
import os
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

_SERVICE_NAME = "nba-scout"
_configured = False


def _otel_available() -> bool:
    try:
        import opentelemetry.sdk.trace  # noqa: F401
    except ImportError:
        return False
    return True


def tracing_requested() -> bool:
    return bool(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")) or os.environ.get(
        "NBA_SCOUT_OTEL_CONSOLE", ""
    ).lower() in {"1", "true", "yes"}


def setup_telemetry(app: Any | None = None, exporter: Any | None = None) -> bool:
    """Configure the tracer provider once. Returns True when tracing is active.

    `exporter` lets tests inject an in-memory exporter.
    """
    global _configured
    if _configured:
        _instrument(app)  # the provider is process-wide; each app still needs instrumenting
        return True
    if exporter is None and not tracing_requested():
        return False
    if not _otel_available():
        log.warning("tracing requested but the 'otel' extra is not installed")
        return False

    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import (
        BatchSpanProcessor,
        ConsoleSpanExporter,
        SimpleSpanProcessor,
    )

    provider = TracerProvider(resource=Resource.create({"service.name": _SERVICE_NAME}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    elif os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    else:
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)
    _configured = True
    _instrument(app)
    log.info("OpenTelemetry tracing enabled")
    return True


def _instrument(app: Any | None) -> None:
    if app is None:
        return
    from opentelemetry import trace
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app, tracer_provider=trace.get_tracer_provider())


def _annotate(span: Any, node: str, delta: dict[str, Any] | None) -> None:
    if not delta:
        return
    if "route" in delta:
        span.set_attribute("nba_scout.route", ",".join(delta["route"]))
    if "retrieved" in delta:
        span.set_attribute("nba_scout.retrieved_chunks", len(delta["retrieved"]))
    if "answer" in delta:
        span.set_attribute("nba_scout.answer_chars", len(delta["answer"]))


def traced(node: str) -> Callable[[Callable], Callable]:
    """Decorator: run a graph node inside a span (no-op when tracing is off)."""

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any):
            if not _otel_available():
                return fn(*args, **kwargs)
            from opentelemetry import trace
            from opentelemetry.trace import Status, StatusCode

            tracer = trace.get_tracer(_SERVICE_NAME)
            with tracer.start_as_current_span(f"node.{node}") as span:
                span.set_attribute("nba_scout.node", node)
                try:
                    result = fn(*args, **kwargs)
                except Exception as e:
                    span.record_exception(e)
                    span.set_status(Status(StatusCode.ERROR, str(e)))
                    raise
                _annotate(span, node, result if isinstance(result, dict) else None)
                return result

        return wrapper

    return decorator
