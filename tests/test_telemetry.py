"""Tracing tests, using an in-memory span exporter (no collector needed)."""

from __future__ import annotations

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from starlette.testclient import TestClient

from nba_scout import telemetry
from nba_scout.agents.graph import answer_question
from nba_scout.api.app import create_app
from nba_scout.ingest import ingest


@pytest.fixture(scope="session")
def exporter():
    # The tracer provider is process-wide and can only be set once.
    exp = InMemorySpanExporter()
    telemetry.setup_telemetry(exporter=exp)
    return exp


@pytest.fixture(autouse=True)
def _clean(exporter):
    exporter.clear()
    yield
    exporter.clear()


def test_tracing_is_off_without_configuration(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("NBA_SCOUT_OTEL_CONSOLE", raising=False)
    assert telemetry.tracing_requested() is False


def test_traced_wraps_a_node_in_a_span_with_attributes(exporter):
    @telemetry.traced("demo")
    def node(state):
        return {"route": ["rules", "stats"], "answer": "abc"}

    assert node({}) == {"route": ["rules", "stats"], "answer": "abc"}

    (span,) = exporter.get_finished_spans()
    assert span.name == "node.demo"
    assert span.attributes["nba_scout.route"] == "rules,stats"
    assert span.attributes["nba_scout.answer_chars"] == 3


def test_traced_records_exceptions(exporter):
    @telemetry.traced("boom")
    def node(state):
        raise ValueError("nope")

    with pytest.raises(ValueError):
        node({})

    (span,) = exporter.get_finished_spans()
    assert span.status.status_code.name == "ERROR"
    assert any(e.name == "exception" for e in span.events)


def test_graph_emits_one_span_per_node(exporter, fake_embedder, memory_store, fake_chat):
    ingest(reset=True)
    fake_chat.route_agents = ("rules", "stats")
    answer_question("flagrant 2 and who leads the league?")

    names = {s.name for s in exporter.get_finished_spans()}
    assert {"node.router", "node.rules", "node.stats", "node.synthesis"} <= names


def test_node_spans_are_children_of_the_request_span(
    exporter, fake_embedder, memory_store, fake_chat
):
    ingest(reset=True)
    fake_chat.route_agents = ("rules",)

    client = TestClient(create_app())
    assert client.post("/ask", json={"question": "what is a clear-path foul?"}).status_code == 200

    spans = exporter.get_finished_spans()
    (root,) = [s for s in spans if s.name == "POST /ask"]
    node_spans = [s for s in spans if s.name.startswith("node.")]
    assert {s.name for s in node_spans} >= {"node.router", "node.rules", "node.synthesis"}
    for s in node_spans:
        assert s.context.trace_id == root.context.trace_id
        assert s.parent is not None and s.parent.span_id == root.context.span_id
