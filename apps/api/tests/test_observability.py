"""Langfuse traces (spec 13): complete for judges, safe to publish. Uses the real SDK with an in-memory exporter, and
the real LLM wrapper over a fake HTTP transport."""
from __future__ import annotations

import json
import uuid

import anthropic
import httpx2
import pytest
from langfuse import Langfuse, is_langfuse_span
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import observability
from app.config import settings
from app.services import llm
from tests.test_graph import CHILD, OFFICER, SCENARIO_B, category, draft

NODES = ["classify", "policy_gate", "case_memory", "dedup", "decide_and_act"]


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    client = Langfuse(
        public_key=f"pk-test-{uuid.uuid4()}", secret_key="sk-test", base_url="https://langfuse.invalid", span_exporter=exporter,
        tracer_provider=TracerProvider(), should_export_span=is_langfuse_span,
    )
    client._project_id = "proj"
    monkeypatch.setattr(observability, "_client", client)

    class Spans:
        def all(self):
            client.flush()
            return sorted(exporter.get_finished_spans(), key=lambda s: s.start_time)

        def one(self, name):
            return next(s for s in self.all() if s.name == name)

        def names(self):
            return [s.name for s in self.all()]

        def dump(self) -> str:
            """Everything that would leave this machine."""
            return "\n".join(s.to_json() for s in self.all())

    yield Spans()
    client.shutdown()


@pytest.fixture
def ai(monkeypatch):
    """A fake Anthropic server behind the real SDK and wrapper."""

    def install(intake, classification, evidence=None):
        evidence = evidence or {"summary": "Crews repaired it.", "typical_resolution_days": None, "cited_case_ids": [], "confidence": "low"}

        def handler(request):
            system = json.loads(request.content)["system"][0]["text"]
            answer = (classification.model_dump() if "Classification Agent" in system
                      else evidence if "Case Memory" in system else intake.model_dump())
            if isinstance(answer, int):
                return httpx2.Response(answer, json={"type": "error", "error": {"type": "api_error", "message": "x"}})
            return httpx2.Response(200, json={
                "id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
                "stop_sequence": None, "content": [{"type": "text", "text": json.dumps(answer)}],
                "usage": {"input_tokens": 900, "output_tokens": 120, "cache_read_input_tokens": 700},
            })

        client = anthropic.Anthropic(api_key="x", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
        monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "x")
        monkeypatch.setattr(llm, "get_client", lambda: client)

    return install


@pytest.fixture
def file_for_real(client, db, ai):
    """Like `file_ticket`, but through the real LLM wrapper."""
    from sqlalchemy import text as sql
    db.execute(sql("UPDATE tickets SET created_at = created_at - interval '30 days'"))
    db.commit()

    def _file(intake, classification, text="complaint", evidence=None):
        ai(intake, classification, evidence)
        headers = {"X-Citizen-Id": client.post("/api/citizens", json={"display_name": "Ramesh", "phone": "9876543210"}).json()["citizen_id"]}
        session = client.post("/api/intake/sessions", json={}, headers=headers).json()["session_id"]
        client.post(f"/api/intake/{session}/message", json={"text": text}, headers=headers)
        ticket_id = client.post(f"/api/intake/{session}/confirm", json={}, headers=headers).json()["ticket_id"]
        return client.get(f"/api/review/{ticket_id}", headers=OFFICER).json()

    return _file


def attribute(span, name):
    value = span.attributes[f"langfuse.{name}"]
    return json.loads(value) if isinstance(value, str) and value[:1] in "{[" else value


def test_one_trace_shows_every_step(file_for_real, spans):
    p = file_for_real(draft(), category("C001"))
    names = spans.names()
    assert len({s.context.trace_id for s in spans.all()}) == 1
    assert names[:2] == ["intake", "intake_agent"]
    assert [n for n in names if n in NODES] == NODES
    assert {"classify_agent", "case_memory_agent", "tool:assign_department", "tool:update_status", "tool:fire_webhook",
            "tool:notify_citizen"} <= set(names)
    parents = {s.context.span_id: s.name for s in spans.all()}
    parent = lambda name: parents[spans.one(name).parent.span_id]  # noqa: E731
    assert parent("classify_agent") == "classify" and parent("tool:fire_webhook") == "decide_and_act" and parent("dedup") == "ticket-run"

    gate = attribute(spans.one("policy_gate"), "observation.output")
    assert gate["route"] == "auto" and "R_AUTO_OK" in gate["rules"]
    assert len(attribute(spans.one("case_memory"), "observation.output")["retrieved_cases"]) == 5
    generation = spans.one("classify_agent")
    assert generation.attributes["langfuse.observation.type"] == "generation"
    assert attribute(generation, "observation.usage_details")["input"] == 900
    assert "pothole" in attribute(generation, "observation.input")  # a routine complaint's redacted text is shown
    assert attribute(generation, "observation.output")["rationale"]
    assert p["trace_url"].startswith("https://langfuse.invalid/project/proj/traces/")


def test_trace_is_labelled_public_and_linked_everywhere(client, file_for_real, spans):
    p = file_for_real(draft(language="mr"), category("C001"))
    root = spans.one("ticket-run")
    assert root.attributes["langfuse.trace.public"] is True and root.attributes["session.id"] == p["ticket_id"]
    assert set(root.attributes["langfuse.trace.tags"]) == {"route:auto", "rule:R_AUTO_OK", "lang:mr", "entry:new"}
    trace_id = format(root.context.trace_id, "032x")
    assert {a["trace_id"] for a in p["audit"] if a["actor_type"] == "AI_SYSTEM"} == {trace_id}
    assert p["trace_url"].endswith(trace_id) and p["webhooks"][0]["payload"]["trace_url"] == p["trace_url"]
    listed = next(t for t in client.get("/api/traces").json() if t["ticket_id"] == p["ticket_id"])
    assert listed == {"ticket_id": p["ticket_id"], "trace_url": p["trace_url"], "route": "auto", "primary_rule": "R_AUTO_OK",
                      "created_at": p["created_at"]}


def test_sensitive_trace_shows_the_decision_but_not_the_complaint(file_for_real, spans):
    p = file_for_real(draft(**CHILD), category("C018", 0.96), text=SCENARIO_B)
    dump = spans.dump()
    for secret in ("Ramesh", "9876543210", "dhaba", "beaten", "bus stand", SCENARIO_B[:30], "Matches the subcategory"):
        assert secret not in dump, secret
    gate = attribute(spans.one("policy_gate"), "observation.output")
    assert gate["primary_rule"] == "R1_SENSITIVE" and gate["identity_protected"] is True and gate["route"] == "human"
    assert not {"tool:fire_webhook", "tool:assign_department"} & set(spans.names())
    assert p["trace_url"]


@pytest.mark.parametrize("answer", [category(None, 0.2), category("C999", 0.9)])
def test_unclassified_complaint_is_treated_as_possibly_sensitive(file_for_real, spans, answer):
    file_for_real(draft(**CHILD), answer, text=SCENARIO_B)
    assert "dhaba" not in spans.dump() and "bus stand" not in spans.dump()


def test_routine_trace_has_no_pii_and_no_callback_signature(file_for_real, spans, webhook):
    leaky = draft(description_en="Ramesh 9876543210 says there is a pothole.", description_original="रमेश खड्डा",
                  description_redacted="Ramesh 9876543210 r@mail.in says there is a pothole.")
    file_for_real(leaky, category("C001"), text="रमेश 9876543210 खड्डा")
    dump = spans.dump()
    for secret in ("Ramesh", "रमेश", "\\u0930\\u092e\\u0947\\u0936", "9876543210", "r@mail.in"):
        assert secret not in dump, secret
    signature = webhook.sent[0][1]["callback_url"].split("sig=")[1]
    assert signature not in dump and "department-callback" not in dump


def test_failed_ai_call_is_visible_without_text(file_for_real, spans):
    p = file_for_real(draft(), category("C001"), evidence=529)
    span = spans.one("case_memory_agent")
    assert span.attributes["langfuse.observation.level"] == "ERROR"
    assert span.attributes["langfuse.observation.status_message"] == "http_529"
    assert spans.one("case_memory").attributes["langfuse.observation.level"] == "ERROR"
    assert p["route"] == "human" and "R7_LLM_UNAVAILABLE" in p["gate_rule_ids"]
    assert "rule:R7_LLM_UNAVAILABLE" in spans.one("ticket-run").attributes["langfuse.trace.tags"]


def test_exception_messages_never_reach_the_trace(spans):
    with pytest.raises(RuntimeError), observability.trace("seed", "ticket-run"), observability.observe("step"):
        raise RuntimeError("secret complaint text")
    assert "secret complaint" not in spans.dump()
    assert spans.one("step").attributes["langfuse.observation.status_message"] == "RuntimeError"
    assert observability.current_trace_id() is None


def test_private_mode(client, file_for_real, spans, monkeypatch):
    monkeypatch.setattr(settings, "LANGFUSE_TRACES_PUBLIC", False)
    file_for_real(draft(), category("C001"))
    assert "langfuse.trace.public" not in spans.one("ticket-run").attributes
    assert client.get("/api/traces").json() == []


def test_officer_work_is_not_traced(client, file_for_real, spans):
    p = file_for_real(draft(**CHILD), category("C018", 0.96))
    before = len(spans.all())
    body = {"action": "approve_assignment"}
    assert client.post(f"/api/review/{p['ticket_id']}/action", json=body, headers=OFFICER).json()["status"] == "ASSIGNED"
    assert len(spans.all()) == before


def test_broken_tracing_never_breaks_a_ticket(file_for_real, monkeypatch):
    class Broken:
        def __getattr__(self, name):
            raise ConnectionError(name)
    monkeypatch.setattr(observability, "_client", Broken())
    p = file_for_real(draft(), category("C001"))
    assert p["status"] == "ASSIGNED" and p["trace_url"] is None


def test_without_keys_tracing_is_off(client, file_ticket):
    p = file_ticket(draft(), category("C001")).packet()
    assert p["trace_url"] is None and all(a["trace_id"] is None for a in p["audit"])
    assert client.get("/api/meta/health").json()["langfuse"] == "disabled"


def test_wrong_keys_are_reported_and_harmless(monkeypatch):
    monkeypatch.setattr(observability, "_client", None)
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", f"pk-test-{uuid.uuid4()}")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", "wrong")
    monkeypatch.setattr(settings, "LANGFUSE_BASE_URL", "http://127.0.0.1:9")  # nothing listens here
    observability.init()
    assert observability.health() == "error"
    observability.shutdown()


def test_sla_run_is_traced_only_when_it_does_something(file_ticket, db, spans):
    from sqlalchemy import text as sql

    from app.services.sla_predictor import run_predictor
    db.execute(sql("UPDATE tickets SET status = 'CLOSED'"))
    db.commit()
    t = file_ticket(draft(), category("C005"))
    before = len(spans.all())
    run_predictor()
    assert len(spans.all()) == before
    db.execute(sql("UPDATE tickets SET created_at = created_at - interval '40 hours', due_at = due_at - interval '40 hours' WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    run_predictor()
    new = spans.all()[before:]
    assert {"sla-run", f"assess:{t.id}", "tool:raise_escalation", "tool:fire_webhook"} <= {s.name for s in new}
    trace_ids = {format(s.context.trace_id, "032x") for s in new}
    assert {a["trace_id"] for a in t.packet()["audit"] if a["actor_type"] == "SCHEDULER"} == trace_ids
