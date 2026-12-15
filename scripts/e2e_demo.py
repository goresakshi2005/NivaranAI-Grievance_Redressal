"""Runs demo scenarios A, B and C (spec 16) against a running stack with the real AI, compares them with the expected
results and prints the public trace links. Exits with 1 if any check fails.

Run from apps/api: `python ../../scripts/e2e_demo.py http://localhost:8000 <officer token>`"""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))
from app.seed.demo_tickets import STEP_TIMEOUT_SECONDS, Demo, DemoError, Filed, load_inputs  # noqa: E402

failed: list[str] = []
links: list[tuple[str, str | None]] = []


def check(name: str, ok: bool, got: object = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"   got: {got}"))
    if not ok:
        failed.append(name)


def file(demo: Demo, key: str) -> tuple[Filed, dict]:
    item = next(i for i in load_inputs() if i["key"] == key)
    ticket = demo.file(item["text"], item["language"], item.get("name"))
    packet = ticket.packet()
    links.append((f"{key} {ticket.id}", packet["trace_url"]))
    return ticket, packet


def category(packet: dict) -> str | None:
    return packet["category"] and packet["category"]["id"]


def scenario_a(demo: Demo) -> None:
    print("\nScenario A: routine complaint in Marathi, automatic lane")
    t, p = file(demo, "A")
    draft = t.reply["draft"]
    check("language is Marathi", draft["language"] == "mr", draft["language"])
    check("taluka is Nanded", draft["taluka"] == "Nanded", draft["taluka"])
    check("urgency is high", draft["urgency"] == "high", draft["urgency"])
    check("category C001 with confidence 0.85 or more", category(p) == "C001" and (p["confidence"] or 0) >= 0.85, (category(p), p["confidence"]))
    check("rule R_AUTO_OK", p["gate_rule_ids"] == ["R_AUTO_OK"], p["gate_rule_ids"])
    check("assigned to D001", p["status"] == "ASSIGNED" and p["department"]["id"] == "D001", (p["status"], p["department"]))
    # The spec expects HIGH, but its own formula can give CRITICAL here (docs/DECISIONS.md, open question under M3).
    check("priority HIGH or above", p["priority_label"] in ("HIGH", "CRITICAL"), p["priority_label"])
    check("work order delivered to MOCK-WEBHOOK-D001",
          any(w["mock_webhook_id"] == "MOCK-WEBHOOK-D001" and w["response_code"] == 200 for w in p["webhooks"]), p["webhooks"])
    check("evidence cites real past cases", bool((p["evidence_summary"] or {}).get("cited_case_ids")), p["evidence_summary"])
    check("message to the citizen is in Marathi", "तक्रार" in t.citizen_view()["notifications"][0]["message"])
    if p["status"] == "ASSIGNED":
        check("resolution proposed after completion", t.department_completes()["status"] == "RESOLVED_PENDING_CONFIRMATION")
        check("closed by the citizen", t.confirm()["status"] == "CLOSED")


def scenario_b(demo: Demo) -> None:
    print("\nScenario B: sensitive complaint, human lane")
    t, p = file(demo, "B")
    check("category C018", category(p) == "C018", category(p))
    check("rules R1, R2, R3 and R5, with R1 first",
          p["gate_rule_ids"][:1] == ["R1_SENSITIVE"] and {"R2_IDENTITY_HIDING", "R3_AUTO_NOT_ALLOWED", "R5_RISK_SIGNAL"} <= set(p["gate_rule_ids"]),
          p["gate_rule_ids"])
    check("waits for an officer, nothing assigned or sent", p["status"] == "UNDER_REVIEW" and not p["assignee"] and not p["webhooks"], p["status"])
    check("identity protected", p["identity_protected"])
    check("priority CRITICAL", p["priority_label"] == "CRITICAL", p["priority_label"])
    check("name and phone are masked", "[NAME]" in p["summary"] and "[PHONE]" in p["summary"], p["summary"])
    check("no name or phone anywhere in the officer view", "Ramesh" not in str(p) and "9876543210" not in str(p))
    check("the citizen is not told the department", t.citizen_view()["department"] is None)


def scenario_c(demo: Demo) -> None:
    print("\nScenario C: three reports of one leak, in Hindi, Hinglish and Marathi")
    tickets = [file(demo, key)[0] for key in ("C1", "C2", "C3")]
    packets = [t.packet() for t in tickets]
    languages = [t.reply["draft"]["language"] for t in tickets]
    check("languages are Hindi, Hindi and Marathi", languages == ["hi", "hi", "mr"], languages)
    check("all three are C003 for D002", all(category(p) == "C003" and p["department"]["id"] == "D002" for p in packets), [category(p) for p in packets])
    incidents = {(p["incident"] or {}).get("id") for p in packets}
    check("one incident with all three", len(incidents) == 1 and None not in incidents and packets[0]["incident"]["count"] >= 3, [p["incident"] for p in packets])
    check("three separate tickets", len({t.id for t in tickets}) == 3)
    told = [sum(n["template_id"] == "DUPLICATE_LINKED" and n["channel"] == "app" for n in p["notifications"]) for p in packets]
    check("each citizen told exactly once", told == [1, 1, 1], told)

    print("\nScenario C, deadline part: water quality, 2-day SLA, 40 hours old")
    t, p = file(demo, "SLA")
    check("category C005", category(p) == "C005", category(p))
    t.assign("Water quality problem in Loha.")
    t.backdate(40)
    demo._call("POST", "/sla/run", demo.officer, json={})
    p = t.packet()
    check("risk 0.8 or more, escalation level 1", (p["sla"]["risk_score"] or 0) >= 0.8 and p["sla"]["escalation_level"] == 1, p["sla"])
    check("escalation sent to D002", any(w["kind"] == "escalation" and w["department_id"] == "D002" for w in p["webhooks"]))
    check("the citizen was told", any(n["template_id"] == "TICKET_ESCALATED" for n in p["notifications"]))
    check("logged by the scheduler", any(a["actor_type"] == "SCHEDULER" and a["rule_id"] == "SLA_RISK_HIGH" for a in p["audit"]))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    with httpx.Client(base_url=sys.argv[1], timeout=STEP_TIMEOUT_SECONDS) as http:
        health = http.get("/api/meta/health").json()
        print("health:", health)
        check("the AI is on", health["llm"] == "ok", health["llm"])
        check("Langfuse accepts the keys", health["langfuse"] == "ok", health["langfuse"])
        demo = Demo(http, sys.argv[2])
        for scenario in (scenario_a, scenario_b, scenario_c):
            try:
                scenario(demo)
            except DemoError as exc:
                check(scenario.__name__, False, exc)
    print("\nPublic traces (open each one in a private window):")
    for name, url in links:
        print(f"  {name}: {url}")
    check("every ticket has a trace link", bool(links) and all(url for _, url in links))
    print(f"\n{'ALL CHECKS PASSED' if not failed else f'{len(failed)} CHECKS FAILED: ' + '; '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
